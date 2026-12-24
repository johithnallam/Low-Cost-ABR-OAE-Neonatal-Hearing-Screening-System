"""Stage 2 tests: sample blocks, binary CRC-16 framing, sequence checks, calibration & signal quality."""

import json
import math
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.services.serial_manager import (
    MSG_ABR_BLOCK,
    PacketValidationError,
    SerialManager,
    crc16_ccitt,
    decode_binary_frame,
    encode_binary_frame,
    validate_packet,
)
from app.services.signal_processing import assess_abr_quality, assess_oae_quality
from tests.conftest import login_as


def _sample_block_json(samples, msg_id=1, include_crc=True, **overrides):
    pkt = {
        "protocol_version": "1.0",
        "device": "STM32_NUCLEO_F446RE",
        "message_id": msg_id,
        "test_type": "ABR",
        "session_id": "S-BLK-1",
        "patient_id": "P-BLK-1",
        "ear": "LEFT",
        "sample_rate_hz": 1000,
        "sample_count": len(samples),
        "amplitude_unit": "uV",
        "acquisition_status": "ACQUIRING",
        "stimulus_count": 10,
        "avg_count": 8,
        "artifact_rejected": 2,
        "samples": samples,
        "signal_quality": "VALID",
    }
    if include_crc:
        canonical = json.dumps(samples, separators=(",", ":")).encode("utf-8")
        pkt["checksum_crc16"] = f"{crc16_ccitt(canonical):04X}"
    pkt.update(overrides)
    return json.dumps(pkt)


def test_sample_block_validation_and_crc():
    raw = _sample_block_json([0.2, 0.4, 0.3, -0.1])
    parsed = validate_packet(raw)
    assert parsed["sample_count"] == 4
    assert parsed["samples"] == [0.2, 0.4, 0.3, -0.1]
    assert parsed["stimulus_count"] == 10
    assert parsed["avg_count"] == 8
    assert parsed["artifact_rejected"] == 2

    # Bad CRC rejected
    with pytest.raises(PacketValidationError):
        validate_packet(_sample_block_json([0.2, 0.4], checksum_crc16="DEAD"))

    # sample_count mismatch rejected
    with pytest.raises(PacketValidationError):
        validate_packet(_sample_block_json([0.2, 0.4], sample_count=5, include_crc=False))

    # Empty sample array rejected
    with pytest.raises(PacketValidationError):
        validate_packet(_sample_block_json([], include_crc=False))


def test_binary_frame_round_trip_and_corruption_detection():
    payload = b"\x01\x02\x03\x04test"
    frame = encode_binary_frame(MSG_ABR_BLOCK, 42, payload)
    decoded = decode_binary_frame(frame)
    assert decoded["crc_valid"] is True
    assert decoded["msg_type"] == MSG_ABR_BLOCK
    assert decoded["sequence_id"] == 42
    assert decoded["payload"] == payload

    # Flip one bit -> CRC must fail
    corrupted = bytearray(frame)
    corrupted[-3] ^= 0x01
    with pytest.raises(PacketValidationError):
        decode_binary_frame(bytes(corrupted))

    # Corrupt sync byte
    bad_sync = bytearray(frame)
    bad_sync[0] = 0x00
    with pytest.raises(PacketValidationError):
        decode_binary_frame(bytes(bad_sync))

    # Truncated frame
    with pytest.raises(PacketValidationError):
        decode_binary_frame(frame[:-2])


def test_missing_and_out_of_order_sequence_detection():
    sm = SerialManager()
    sm.ingest_raw_line(_sample_block_json([1.0, 2.0], msg_id=10))
    sm.ingest_raw_line(_sample_block_json([3.0, 4.0], msg_id=13))  # 11 and 12 missing
    sm.ingest_raw_line(_sample_block_json([5.0, 6.0], msg_id=11))  # out-of-order late packet

    st = sm.get_status()
    assert st["missing_packet_count"] == 2
    assert st["out_of_order_count"] == 1
    assert st["sample_total"] == 6
    assert st["connection_status"] == "DISCONNECTED"
    assert st["acquisition_status"] == "ACQUIRING"


def test_calibration_lifecycle_and_fft_unit_gating(client):
    login_as(client, "researcher", "ResearchPass123!")

    # Default is NOT_CALIBRATED with zero fake values
    init = client.get("/api/v1/calibration/OAE").get_json()["data"]
    assert init["status"] == "NOT_CALIBRATED"
    assert init["is_valid"] is False
    assert init["mic_sensitivity_mv_pa"] is None

    # Cannot mark CALIBRATED without instrument measurements
    bad = client.put("/api/v1/calibration/OAE", json={"status": "CALIBRATED"})
    assert bad.status_code == 400

    # FFT before calibration returns relative dB
    sr = 8000.0
    sig = [math.sin(2 * math.pi * 2000.0 * i / sr) for i in range(128)]
    sp_uncal = client.post("/api/v1/oae/fft", json={"samples": sig, "sample_rate_hz": sr}).get_json()["data"]
    assert sp_uncal["calibrated"] is False
    assert sp_uncal["unit"] == "dB (rel.)"

    # Record valid OAE calibration -> FFT returns dB SPL
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    ok = client.put(
        "/api/v1/calibration/OAE",
        json={
            "status": "CALIBRATED",
            "instrument_id": "COUPLER-94DB-01",
            "mic_sensitivity_mv_pa": 12.5,
            "reference_spl_db": 94.0,
            "expires_at": future,
        },
    )
    assert ok.status_code == 200
    assert ok.get_json()["data"]["is_valid"] is True

    sp_cal = client.post("/api/v1/oae/fft", json={"samples": sig, "sample_rate_hz": sr}).get_json()["data"]
    assert sp_cal["calibrated"] is True
    assert sp_cal["unit"] == "dB SPL"

    # Expired calibration automatically downgrades and blocks calibrated units
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    exp = client.put("/api/v1/calibration/OAE", json={"status": "CALIBRATED", "expires_at": past}).get_json()["data"]
    assert exp["status"] == "CALIBRATION_EXPIRED"
    assert exp["is_valid"] is False

    sp_exp = client.post("/api/v1/oae/fft", json={"samples": sig, "sample_rate_hz": sr}).get_json()["data"]
    assert sp_exp["calibrated"] is False
    assert sp_exp["unit"] == "dB (rel.)"


def test_signal_quality_abr_artifacts_and_oae_stimulus_contamination():
    samples = [0.2] * 30 + [120.0, -110.0]
    abr_q = assess_abr_quality(samples, sample_rate_hz=1000.0, avg_count=50, artifact_threshold=50.0)
    assert abr_q["artifact_rejected"] == 2
    assert abr_q["acquisition_validity"] == "ARTIFACT_PRESENT"

    sr = 8000.0
    tone = [math.sin(2 * math.pi * 2000.0 * i / sr) for i in range(256)]
    oae_q = assess_oae_quality(tone, sr, stimulus_frequencies_hz=[2000.0])
    assert oae_q["stimulus_contamination"] == "HIGH_STIMULUS_DOMINANCE"
    assert oae_q["stimulus_energy_ratio"] > 0.7


def test_simulated_oae_mode_tags_samples(client):
    login_as(client, "researcher", "ResearchPass123!")
    assert client.post("/api/v1/hardware/demo/start", json={"test_type": "OAE", "sample_rate_hz": 120}).status_code == 200
    time.sleep(0.2)
    live = client.get("/api/v1/oae/live").get_json()["data"]
    assert live["has_data"] is True
    assert all(p["is_simulated"] is True for p in live["samples"])
    assert client.post("/api/v1/hardware/demo/stop").status_code == 200

