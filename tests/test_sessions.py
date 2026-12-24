"""Screening session lifecycle and ear-wise result tests."""

from datetime import date, timedelta

from tests.conftest import login_as


def test_session_lifecycle_and_review(client):
    login_as(client, "researcher", "ResearchPass123!")
    dob = (date.today() - timedelta(days=7)).isoformat()
    pid = client.post("/api/v1/patients", json={"patient_name": "SESS-PT", "date_of_birth": dob}).get_json()["data"]["id"]

    # Create independent ABR and OAE sessions
    abr = client.post("/api/v1/sessions", json={"patient_id": pid, "test_type": "ABR", "ear": "LEFT"}).get_json()["data"]
    oae = client.post("/api/v1/sessions", json={"patient_id": pid, "test_type": "OAE", "ear": "RIGHT"}).get_json()["data"]
    assert abr["session_code"] != oae["session_code"]
    assert abr["test_type"] == "ABR"
    assert oae["test_type"] == "OAE"

    # Start & complete ABR
    assert client.post(f"/api/v1/sessions/{abr['id']}/start").status_code == 200
    stop = client.post(f"/api/v1/sessions/{abr['id']}/stop", json={"status": "COMPLETED"})
    assert stop.status_code == 200
    assert stop.get_json()["data"]["status"] == "COMPLETED"

    # Researcher cannot submit reviewer interpretation
    assert client.post(f"/api/v1/sessions/{abr['id']}/review", json={"interpretation_status": "PASS"}).status_code == 403
    client.post("/api/v1/auth/logout")

    # Reviewer can record interpretation
    login_as(client, "reviewer", "ReviewPass123!")
    rev = client.post(
        f"/api/v1/sessions/{abr['id']}/review",
        json={"interpretation_status": "INCONCLUSIVE", "reviewer_notes": "Electrode contact drift"},
    )
    assert rev.status_code == 200
    assert rev.get_json()["data"]["abr_result"]["interpretation_status"] == "INCONCLUSIVE"

    # Results matrix separates ears and modalities
    matrix = client.get("/api/v1/results").get_json()["data"]
    row = next(r for r in matrix if r["patient_id"] == pid)
    assert row["left_abr"]["interpretation_status"] == "INCONCLUSIVE"
    assert row["right_abr"] is None
    assert row["right_oae"] is not None
    assert row["left_oae"] is None

