"""ReportLab PDF generation, download, review workflow, and dashboard SQLite stats tests."""

import math
from datetime import date, timedelta

from tests.conftest import login_as


def test_pdf_report_generation_review_and_dashboard_stats(client):
    login_as(client, "researcher", "ResearchPass123!")
    dob = (date.today() - timedelta(days=20)).isoformat()
    pid = client.post("/api/v1/patients", json={"patient_name": "RPT-PT", "date_of_birth": dob}).get_json()["data"]["id"]
    abr_sid = client.post("/api/v1/sessions", json={"patient_id": pid, "test_type": "ABR", "ear": "LEFT"}).get_json()["data"]["id"]
    oae_sid = client.post("/api/v1/sessions", json={"patient_id": pid, "test_type": "OAE", "ear": "RIGHT"}).get_json()["data"]["id"]

    # Attach waveform data so ReportLab renders vector plots
    client.post(
        "/api/v1/abr/data",
        json={"session_id": abr_sid, "samples": [math.sin(i * 0.2) for i in range(100)], "sample_rate_hz": 1000, "is_simulated": True},
    )
    client.post(
        "/api/v1/oae/data",
        json={"session_id": oae_sid, "samples": [math.sin(2 * math.pi * 1500 * i / 8000) for i in range(128)], "sample_rate_hz": 8000, "is_simulated": True},
    )

    rep = client.post(
        "/api/v1/reports/generate",
        json={"patient_id": pid, "observations": "Experimental prototype check", "technical_remarks": "Software test"},
    )
    assert rep.status_code == 201
    rid = rep.get_json()["data"]["id"]

    # Download returns valid PDF
    dl = client.get(f"/api/v1/reports/{rid}/download")
    assert dl.status_code == 200
    assert dl.data.startswith(b"%PDF-")
    assert dl.mimetype == "application/pdf"

    # Preview returns valid PDF inline
    pv = client.get(f"/api/v1/reports/{rid}/preview")
    assert pv.status_code == 200
    assert pv.data.startswith(b"%PDF-")

    # Dashboard statistics come from SQLite accurately
    stats = client.get("/api/v1/dashboard/statistics").get_json()["data"]["totals"]
    assert stats["patients"] == 1
    assert stats["abr_sessions"] == 1
    assert stats["oae_sessions"] == 1
    assert stats["waveforms"] == 2
    assert stats["reports"] == 1

    # Reviewer approves report
    client.post("/api/v1/auth/logout")
    login_as(client, "reviewer", "ReviewPass123!")
    rv = client.post(f"/api/v1/reports/{rid}/review", json={"review_status": "APPROVED", "review_comments": "Looks accurate"})
    assert rv.status_code == 200
    assert rv.get_json()["data"]["review_status"] == "APPROVED"

