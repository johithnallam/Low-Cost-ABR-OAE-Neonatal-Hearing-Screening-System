"""Patient CRUD, sensitive data protection, archive, and CSV export tests."""

from datetime import date, timedelta

from tests.conftest import login_as


def test_patient_crud_and_age_days(client):
    login_as(client, "admin", "AdminPass123!")
    dob = (date.today() - timedelta(days=14)).isoformat()
    r = client.post(
        "/api/v1/patients",
        json={
            "patient_name": "SUBJ-NEO-001",
            "date_of_birth": dob,
            "gender": "Female",
            "centre_id": "NS-LAB-01",
            "guardian_contact": "+91-9000000001",
            "medical_notes": "Academic test subject",
        },
    )
    assert r.status_code == 201
    p = r.get_json()["data"]
    assert p["age_days"] == 14
    assert p["guardian_contact"] == "+91-9000000001"
    pid = p["id"]

    # Update
    ur = client.put(f"/api/v1/patients/{pid}", json={"medical_notes": "Updated note"})
    assert ur.status_code == 200
    assert ur.get_json()["data"]["medical_notes"] == "Updated note"

    # Search
    sr = client.get("/api/v1/patients?search=SUBJ-NEO-001")
    assert sr.status_code == 200
    assert len(sr.get_json()["data"]) == 1

    # CSV export
    csv_r = client.get("/api/v1/patients/export")
    assert csv_r.status_code == 200
    assert "SUBJ-NEO-001" in csv_r.data.decode("utf-8")

    # Archive & restore
    ar = client.post(f"/api/v1/patients/{pid}/archive", json={"restore": False})
    assert ar.status_code == 200
    assert ar.get_json()["data"]["is_archived"] is True

    rr = client.post(f"/api/v1/patients/{pid}/archive", json={"restore": True})
    assert rr.status_code == 200
    assert rr.get_json()["data"]["is_archived"] is False

    # Delete (admin allowed)
    dr = client.delete(f"/api/v1/patients/{pid}")
    assert dr.status_code == 200


def test_guardian_contact_restricted_for_reviewer_and_delete_blocked(client):
    login_as(client, "researcher", "ResearchPass123!")
    dob = (date.today() - timedelta(days=5)).isoformat()
    cr = client.post(
        "/api/v1/patients",
        json={"patient_name": "CODED-002", "date_of_birth": dob, "guardian_contact": "SECRET-PHONE"},
    )
    pid = cr.get_json()["data"]["id"]
    # Researcher cannot hard-delete
    assert client.delete(f"/api/v1/patients/{pid}").status_code == 403
    client.post("/api/v1/auth/logout")

    # Reviewer sees masked guardian contact and cannot create patients
    login_as(client, "reviewer", "ReviewPass123!")
    pr = client.get(f"/api/v1/patients/{pid}")
    assert pr.status_code == 200
    assert pr.get_json()["data"]["guardian_contact"] == "*** Restricted ***"
    assert client.post("/api/v1/patients", json={"patient_name": "X", "date_of_birth": dob}).status_code == 403

