"""STM32 JSON Lines serial validation, deduplication, and explicit demo mode tests."""

import json
import time

import pytest

from app.services.serial_manager import PacketValidationError, SerialManager, validate_packet
from tests.conftest import login_as


def _valid_abr_pkt(**overrides):
    pkt = {
        "protocol_version": "1.0",
        "device": "STM32_NUCLEO_F446RE",
        "message_id": 100,
        "test_type": "ABR",
        "session_id": "S001",
        "patient_id": "P001",
        "ear": "LEFT",
        "timestamp": "2026-12-23T10:30:00",
        "sample_rate_hz": 1000,
        "amplitude_uv": 2.5,
        "signal_quality": "VALID",
    }
    pkt.update(overrides)
    return json.dumps(pkt)


def test_valid_abr_and_oae_packets():
    abr = validate_packet(_valid_abr_pkt())
    assert abr["test_type"] == "ABR"
    assert abr["amplitude_uv"] == 2.5
    assert abr["is_simulated"] is False

    oae_raw = json.dumps({
        "protocol_version": "1.0",
        "device": "STM32_NUCLEO_F446RE",
        "message_id": 101,
        "test_type": "OAE",
        "session_id": "S002",
        "patient_id": "P001",
        "ear": "RIGHT",
        "timestamp": "2026-12-23T10:31:00",
        "sample_rate_hz": 8000,
        "microphone_response": 1.25,
    })
    oae = validate_packet(oae_raw)
    assert oae["test_type"] == "OAE"
    assert oae["microphone_response"] == 1.25


@pytest.mark.parametrize(
    "bad_line",
    [
        "{not json",
        json.dumps([1, 2, 3]),
        _valid_abr_pkt(test_type="EEG"),
        _valid_abr_pkt(sample_rate_hz=-10),
        _valid_abr_pkt(sample_rate_hz="fast"),
        _valid_abr_pkt(timestamp="not-a-timestamp"),
        _valid_abr_pkt(amplitude_uv="nan"),
        _valid_abr_pkt(unit="cm"),
        _valid_abr_pkt(ear="MIDDLE"),
        _valid_abr_pkt(protocol_version="9.9"),
        " " * 5000,
    ],
)
def test_invalid_packets_rejected(bad_line):
    with pytest.raises(PacketValidationError):
        validate_packet(bad_line)


def test_session_mismatch_and_deduplication():
    sm = SerialManager()
    sm.bind_session("ABR", "S001", "P001", "LEFT")

    with pytest.raises(PacketValidationError):
        sm.ingest_raw_line(_valid_abr_pkt(patient_id="OTHER_P"))
    with pytest.raises(PacketValidationError):
        sm.ingest_raw_line(_valid_abr_pkt(session_id="OTHER_S"))

    sm.ingest_raw_line(_valid_abr_pkt(message_id=1), source="STM32_SERIAL")
    sm.ingest_raw_line(_valid_abr_pkt(message_id=1), source="STM32_SERIAL")  # duplicate
    st = sm.get_status()
    assert st["packet_count"] == 1
    assert st["duplicate_count"] == 1
    assert len(sm.get_buffer("ABR")) == 1
    assert len(sm.get_buffer("OAE")) == 0


def test_disconnected_emits_no_data_and_demo_tags_simulated(client):
    login_as(client, "researcher", "ResearchPass123!")
    live = client.get("/api/v1/abr/live").get_json()["data"]
    assert live["has_data"] is False
    assert live["message"] == "WAITING FOR HARDWARE DATA"

    # Explicit demo simulator flags every packet as simulated
    assert client.post("/api/v1/hardware/demo/start", json={"test_type": "ABR", "sample_rate_hz": 50}).status_code == 200
    time.sleep(0.2)
    live_demo = client.get("/api/v1/abr/live").get_json()["data"]
    assert live_demo["has_data"] is True
    assert all(p["is_simulated"] is True for p in live_demo["samples"])
    assert client.post("/api/v1/hardware/demo/stop").status_code == 200
