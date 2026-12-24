"""Patient registration, records, search, archive, delete, and CSV export APIs."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

from flask import Blueprint, Response, current_app, request
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.models import (
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    Patient,
    Report,
    ScreeningSession,
    utcnow,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit

patients_bp = Blueprint("patients", __name__)


def _generate_patient_code() -> str:
    prefix = f"NS-{date.today().strftime('%y%m')}-"
    last = (
        Patient.query.filter(Patient.patient_code.like(f"{prefix}%"))
        .order_by(Patient.id.desc())
        .first()
    )
    seq = 1
    if last:
        try:
            seq = int(last.patient_code.split("-")[-1]) + 1
        except (ValueError, IndexError):
            seq = last.id + 1
    return f"{prefix}{seq:04d}"


def _can_view_sensitive() -> bool:
    return current_user.has_role(ROLE_ADMIN, ROLE_RESEARCHER)


@patients_bp.route("/api/v1/patients", methods=["GET"])
@login_required
def list_patients():
    search = request.args.get("search", "").strip()
    include_archived = request.args.get("archived", "0") == "1"
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    sort_by = request.args.get("sort", "created_at")
    sort_dir = request.args.get("dir", "desc").lower()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(
        current_app.config["MAX_PAGE_SIZE"],
        max(1, request.args.get("per_page", current_app.config["DEFAULT_PAGE_SIZE"], type=int)),
    )

    q = Patient.query
    if not include_archived:
        q = q.filter(Patient.archived_at.is_(None))
    if search:
        like = f"%{search}%"
        q = q.filter(
            or_(
                Patient.patient_code.ilike(like),
                Patient.patient_name.ilike(like),
                Patient.centre_id.ilike(like),
            )
        )
    if date_from:
        try:
            df = datetime.fromisoformat(date_from)
            q = q.filter(Patient.created_at >= df)
        except ValueError:
            return api_error("Invalid date_from format (use YYYY-MM-DD).", 400)
    if date_to:
        try:
            dt = datetime.fromisoformat(date_to + "T23:59:59" if len(date_to) == 10 else date_to)
            q = q.filter(Patient.created_at <= dt)
        except ValueError:
            return api_error("Invalid date_to format (use YYYY-MM-DD).", 400)

    sort_col_map = {
        "patient_code": Patient.patient_code,
        "patient_name": Patient.patient_name,
        "date_of_birth": Patient.date_of_birth,
        "created_at": Patient.created_at,
    }
    col = sort_col_map.get(sort_by, Patient.created_at)
    q = q.order_by(col.asc() if sort_dir == "asc" else col.desc())

    pagination = q.paginate(page=page, per_page=per_page, error_out=False)
    sensitive = _can_view_sensitive()
    items = [p.to_dict(include_sensitive=sensitive, include_counts=True) for p in pagination.items]

    return api_ok(
        items,
        pagination={
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages,
        },
    )


@patients_bp.route("/api/v1/patients", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def create_patient():
    data = json_body()
    name = str(data.get("patient_name", "")).strip()
    dob_raw = str(data.get("date_of_birth", "")).strip()
    gender = str(data.get("gender", "")).strip()[:20]
    centre_id = str(data.get("centre_id", current_app.config["RESEARCH_CENTRE"])).strip()[:40]
    guardian = str(data.get("guardian_contact", "")).strip()[:120]
    notes = str(data.get("medical_notes", "")).strip()
    custom_code = str(data.get("patient_code", "")).strip().upper()[:32]

    if not name or len(name) < 2:
        return api_error("Patient name or coded identifier is required (min 2 chars).", 400)
    if not dob_raw:
        return api_error("Date of birth is required.", 400)
    try:
        dob = date.fromisoformat(dob_raw)
    except ValueError:
        return api_error("Invalid date_of_birth format. Use YYYY-MM-DD.", 400)
    if dob > date.today():
        return api_error("Date of birth cannot be in the future.", 400)

    patient_code = custom_code or _generate_patient_code()
    if Patient.query.filter_by(patient_code=patient_code).first():
        return api_error(f"Patient code {patient_code} already exists.", 409, "DUPLICATE_CODE")

    patient = Patient(
        patient_code=patient_code,
        patient_name=name[:120],
        date_of_birth=dob,
        gender=gender or None,
        centre_id=centre_id or current_app.config["RESEARCH_CENTRE"],
        guardian_contact=guardian or None,
        medical_notes=notes or None,
    )
    db.session.add(patient)
    db.session.commit()

    log_audit("PATIENT_CREATED", "Patient", patient.id, {"patient_code": patient.patient_code})
    return api_ok(patient.to_dict(include_sensitive=True, include_counts=True), 201)


@patients_bp.route("/api/v1/patients/<int:patient_id>", methods=["GET"])
@login_required
def get_patient(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return api_error("Patient not found.", 404, "NOT_FOUND")
    data = patient.to_dict(include_sensitive=_can_view_sensitive(), include_counts=True)
    sessions = patient.sessions.order_by(ScreeningSession.created_at.desc()).all()
    data["sessions"] = [s.to_dict(include_details=True) for s in sessions]
    data["reports"] = [r.to_dict() for r in patient.reports.order_by(Report.created_at.desc()).all()]
    return api_ok(data)


@patients_bp.route("/api/v1/patients/<int:patient_id>", methods=["PUT"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def update_patient(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return api_error("Patient not found.", 404, "NOT_FOUND")
    data = json_body()

    if "patient_name" in data:
        name = str(data["patient_name"]).strip()
        if len(name) < 2:
            return api_error("Patient name/identifier must be at least 2 characters.", 400)
        patient.patient_name = name[:120]
    if "date_of_birth" in data:
        try:
            dob = date.fromisoformat(str(data["date_of_birth"]).strip())
        except ValueError:
            return api_error("Invalid date_of_birth.", 400)
        if dob > date.today():
            return api_error("Date of birth cannot be in the future.", 400)
        patient.date_of_birth = dob
    if "gender" in data:
        patient.gender = str(data["gender"]).strip()[:20] or None
    if "centre_id" in data:
        patient.centre_id = str(data["centre_id"]).strip()[:40] or patient.centre_id
    if "guardian_contact" in data:
        patient.guardian_contact = str(data["guardian_contact"]).strip()[:120] or None
    if "medical_notes" in data:
        patient.medical_notes = str(data["medical_notes"]).strip() or None
    if "archived" in data:
        patient.archived_at = utcnow() if data["archived"] else None

    db.session.commit()
    log_audit("PATIENT_UPDATED", "Patient", patient.id, {"patient_code": patient.patient_code})
    return api_ok(patient.to_dict(include_sensitive=True, include_counts=True))


@patients_bp.route("/api/v1/patients/<int:patient_id>/archive", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def archive_patient(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return api_error("Patient not found.", 404, "NOT_FOUND")
    data = json_body()
    restore = bool(data.get("restore", False))
    patient.archived_at = None if restore else utcnow()
    db.session.commit()
    action = "PATIENT_RESTORED" if restore else "PATIENT_ARCHIVED"
    log_audit(action, "Patient", patient.id, {"patient_code": patient.patient_code})
    return api_ok(patient.to_dict(include_sensitive=True, include_counts=True))


@patients_bp.route("/api/v1/patients/<int:patient_id>", methods=["DELETE"])
@login_required
@roles_required(ROLE_ADMIN)
def delete_patient(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return api_error("Patient not found.", 404, "NOT_FOUND")
    code = patient.patient_code
    db.session.delete(patient)
    db.session.commit()
    log_audit("PATIENT_DELETED", "Patient", patient_id, {"patient_code": code})
    return api_ok({"deleted": patient_id, "patient_code": code})


@patients_bp.route("/api/v1/patients/export", methods=["GET"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def export_patients_csv():
    patients = Patient.query.order_by(Patient.created_at.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "patient_code",
            "patient_name",
            "date_of_birth",
            "age_days",
            "gender",
            "centre_id",
            "abr_sessions",
            "oae_sessions",
            "created_at",
            "archived",
        ]
    )
    for p in patients:
        writer.writerow(
            [
                p.patient_code,
                p.patient_name,
                p.date_of_birth.isoformat() if p.date_of_birth else "",
                p.age_days,
                p.gender or "",
                p.centre_id,
                p.sessions.filter_by(test_type="ABR").count(),
                p.sessions.filter_by(test_type="OAE").count(),
                p.created_at.isoformat() if p.created_at else "",
                "YES" if p.is_archived else "NO",
            ]
        )
    log_audit("PATIENTS_EXPORTED_CSV", "Patient", None, {"count": len(patients)})
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=neuroscan_patients.csv"},
    )
