"""Waveform persistence, immutability, DSP metrics, FFT, and Wave I/III/V annotation tests."""

import math
from datetime import date, timedelta

from tests.conftest import login_as


def test_waveform_immutability_processing_and_annotations(client):
    login_as(client, "researcher", "ResearchPass123!")
    dob = (date.today() - timedelta(days=10)).isoformat()
    pid = client.post("/api/v1/patients", json={"patient_name": "WF-PT", "date_of_birth": dob}).get_json()["data"]["id"]
    sid = client.post("/api/v1/sessions", json={"patient_id": pid, "test_type": "ABR", "ear": "LEFT"}).get_json()["data"]["id"]

    # Post synthetic test waveform (explicitly flagged simulated)
    samples = [round(math.sin(2 * math.pi * 50 * i / 1000.0) + 0.5, 4) for i in range(128)]
    r = client.post(
        "/api/v1/abr/data",
        json={"session_id": sid, "samples": samples, "sample_rate_hz": 1000, "amplitude_unit": "uV", "is_simulated": True},
    )
    assert r.status_code == 201
    raw_id = r.get_json()["data"]["waveform"]["id"]
    raw_checksum = r.get_json()["data"]["waveform"]["checksum"]

    # Process & save derived copy -> raw must remain untouched
    pr = client.post(
        f"/api/v1/waveforms/{raw_id}/process",
        json={"mode": "BASELINE_CORRECTED", "save": True},
    )
    assert pr.status_code == 200
    derived = pr.get_json()["data"]["saved_waveform"]
    assert derived["id"] != raw_id
    assert derived["parent_waveform_id"] == raw_id

    raw_reload = client.get(f"/api/v1/waveforms/{raw_id}").get_json()["data"]
    assert raw_reload["checksum_valid"] is True
    assert raw_reload["metadata"]["checksum"] == raw_checksum

    # Manual Wave V annotation
    ann = client.post(
        "/api/v1/abr/annotations",
        json={"session_id": sid, "wave_label": "V", "latency_ms": 5.8, "amplitude_uv": 0.9, "notes": "Manual peak"},
    )
    assert ann.status_code == 201
    assert ann.get_json()["data"]["wave_label"] == "V"

    # CSV export works
    exp = client.get(f"/api/v1/waveforms/{raw_id}/export")
    assert exp.status_code == 200
    assert "amplitude_uV" in exp.data.decode("utf-8")


def test_oae_fft_reports_uncalibrated_relative_db(client):
    login_as(client, "researcher", "ResearchPass123!")
    sr = 8000.0
    samples = [math.sin(2 * math.pi * 2000.0 * i / sr) for i in range(256)]
    r = client.post("/api/v1/oae/fft", json={"samples": samples, "sample_rate_hz": sr})
    assert r.status_code == 200
    sp = r.get_json()["data"]
    assert sp["calibrated"] is False
    assert sp["unit"] == "dB (rel.)"
    assert abs(sp["peak_frequency_hz"] - 2000.0) < 40.0

