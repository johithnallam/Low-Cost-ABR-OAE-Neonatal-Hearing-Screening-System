"""Screening session management and results overview APIs."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from flask import Blueprint, current_app, request
from flask_login import current_user, login_required

from app.extensions import db
from app.models import (
    EARS,
    INTERPRETATION_STATUSES,
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    ROLE_REVIEWER,
    TEST_TYPES,
    ABRResult,
    OAEResult,
    Patient,
    ScreeningSession,
    utcnow,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit

sessions_bp = Blueprint("sessions", __name__)


def _generate_session_code(test_type: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%y%m%d")
    return f"NS-{test_type}-{stamp}-{secrets.token_hex(2).upper()}"


@sessions_bp.route("/api/v1/sessions", methods=["GET"])
@login_required
def list_sessions():
    test_type = request.args.get("test_type", "").strip().upper()
    status = request.args.get("status", "").strip().upper()
    patient_id = request.args.get("patient_id", type=int)
    ear = request.args.get("ear", "").strip().upper()
    include_details = request.args.get("details", "0") == "1"

    q = ScreeningSession.query
    if test_type in TEST_TYPES:
        q = q.filter_by(test_type=test_type)
    if status:
        q = q.filter_by(status=status)
    if patient_id:
        q = q.filter_by(patient_id=patient_id)
    if ear in EARS:
        q = q.filter_by(ear=ear)

    rows = q.order_by(ScreeningSession.created_at.desc()).limit(200).all()
    return api_ok([s.to_dict(include_details=include_details) for s in rows])


@sessions_bp.route("/api/v1/sessions", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def create_session():
    data = json_body()
    patient_id = data.get("patient_id")
    test_type = str(data.get("test_type", "")).strip().upper()
    ear = str(data.get("ear", "")).strip().upper()
    device_id = str(data.get("device_id", "STM32_NUCLEO_F446RE")).strip()[:64]
    notes = str(data.get("technical_notes", "")).strip()
    is_simulated = bool(data.get("is_simulated", False))

    patient = db.session.get(Patient, int(patient_id)) if patient_id else None
    if not patient:
        return api_error("Valid patient_id is required.", 400)
    if test_type not in TEST_TYPES:
        return api_error("test_type must be ABR or OAE.", 400)
    if ear not in EARS:
        return api_error("ear must be LEFT or RIGHT.", 400)

    session_code = _generate_session_code(test_type)
    s = ScreeningSession(
        session_code=session_code,
        patient_id=patient.id,
        operator_id=current_user.id,
        test_type=test_type,
        ear=ear,
        status="CREATED",
        device_id=device_id or "STM32_NUCLEO_F446RE",
        technical_notes=notes or None,
        is_simulated=is_simulated,
    )
    db.session.add(s)
    db.session.flush()

    if test_type == "ABR":
        db.session.add(
            ABRResult(
                session_id=s.id,
                stimulus_type=str(data.get("stimulus_type", "CLICK")).strip()[:40],
                stimulus_intensity=float(data["stimulus_intensity"]) if data.get("stimulus_intensity") not in (None, "") else None,
                stimulus_unit=str(data.get("stimulus_unit", "dB nHL")).strip()[:16],
                repetition_rate=float(data["repetition_rate"]) if data.get("repetition_rate") not in (None, "") else None,
                sample_rate=float(data["sample_rate"]) if data.get("sample_rate") not in (None, "") else None,
                averaging_count=int(data["averaging_count"]) if data.get("averaging_count") not in (None, "") else 0,
                test_duration_s=float(data["test_duration_s"]) if data.get("test_duration_s") not in (None, "") else None,
                signal_quality="NO_DATA",
                interpretation_status="PENDING_REVIEW",
            )
        )
    else:
        db.session.add(
            OAEResult(
                session_id=s.id,
                stimulus_type=str(data.get("stimulus_type", "DPOAE")).strip()[:40],
                stimulus_frequency=str(data.get("stimulus_frequency", "1000,2000,3000,4000")).strip()[:120],
                stimulus_intensity=float(data["stimulus_intensity"]) if data.get("stimulus_intensity") not in (None, "") else None,
                test_duration_s=float(data["test_duration_s"]) if data.get("test_duration_s") not in (None, "") else None,
                microphone_status=str(data.get("microphone_status", "UNVERIFIED")).strip()[:32],
                response_type="MICROPHONE_SIGNAL",
                calibrated=bool(data.get("calibrated", False)),
                signal_quality="NO_DATA",
                interpretation_status="PENDING_REVIEW",
            )
        )

    db.session.commit()
    log_audit("SESSION_CREATED", "ScreeningSession", s.id, {"session_code": s.session_code, "test_type": test_type, "ear": ear})
    return api_ok(s.to_dict(include_details=True), 201)


@sessions_bp.route("/api/v1/sessions/<int:session_id>", methods=["GET"])
@login_required
def get_session(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s:
        return api_error("Session not found.", 404, "NOT_FOUND")
    return api_ok(s.to_dict(include_details=True))


@sessions_bp.route("/api/v1/sessions/<int:session_id>/start", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def start_session(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s:
        return api_error("Session not found.", 404, "NOT_FOUND")
    if s.status in ("CANCELLED", "COMPLETED"):
        return api_error(f"Cannot start a {s.status} session.", 409)

    s.status = "ACTIVE"
    if not s.start_time:
        s.start_time = utcnow()
    db.session.commit()

    sm = current_app.extensions["serial_manager"]
    sm.bind_session(s.test_type, s.session_code, s.patient.patient_code, s.ear)

    log_audit("SESSION_STARTED", "ScreeningSession", s.id, {"session_code": s.session_code})
    return api_ok(s.to_dict(include_details=True))


@sessions_bp.route("/api/v1/sessions/<int:session_id>/stop", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def stop_session(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s:
        return api_error("Session not found.", 404, "NOT_FOUND")
    data = json_body()
    final_status = str(data.get("status", "COMPLETED")).upper()
    if final_status not in ("COMPLETED", "PAUSED", "CANCELLED"):
        final_status = "COMPLETED"

    s.status = final_status
    if final_status in ("COMPLETED", "CANCELLED"):
        s.end_time = utcnow()
    if "technical_notes" in data:
        s.technical_notes = str(data["technical_notes"]).strip() or s.technical_notes
    db.session.commit()

    sm = current_app.extensions["serial_manager"]
    status = sm.get_status()
    bound = status.get("bound_session")
    if bound and bound.get("session_id") == s.session_code:
        sm.unbind_session()

    log_audit("SESSION_STOPPED", "ScreeningSession", s.id, {"session_code": s.session_code, "status": final_status})
    return api_ok(s.to_dict(include_details=True))


@sessions_bp.route("/api/v1/sessions/<int:session_id>/review", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_REVIEWER)
def review_session_result(session_id: int):
    """Reviewer or Admin records non-automated research interpretation status."""
    s = db.session.get(ScreeningSession, session_id)
    if not s:
        return api_error("Session not found.", 404, "NOT_FOUND")
    data = json_body()
    status = str(data.get("interpretation_status", "")).strip().upper()
    notes = str(data.get("reviewer_notes", "")).strip()

    if status not in INTERPRETATION_STATUSES:
        return api_error(f"Invalid interpretation_status. Allowed: {', '.join(INTERPRETATION_STATUSES)}", 400)

    target = s.abr_result if s.test_type == "ABR" else s.oae_result
    if not target:
        return api_error("Result record not found for session.", 404)

    target.interpretation_status = status
    target.reviewer_notes = notes or target.reviewer_notes
    target.reviewed_by = current_user.id
    target.reviewed_at = utcnow()
    db.session.commit()

    log_audit(
        "SESSION_REVIEWED",
        "ScreeningSession",
        s.id,
        {"session_code": s.session_code, "interpretation_status": status},
    )
    return api_ok(s.to_dict(include_details=True))


@sessions_bp.route("/api/v1/results", methods=["GET"])
@login_required
def list_results_matrix():
    """Return ear-wise ABR/OAE results per patient."""
    patients = Patient.query.filter(Patient.archived_at.is_(None)).order_by(Patient.created_at.desc()).limit(100).all()
    rows = []
    for p in patients:
        entry = {
            "patient_id": p.id,
            "patient_code": p.patient_code,
            "patient_name": p.patient_name,
            "age_days": p.age_days,
            "left_abr": None,
            "right_abr": None,
            "left_oae": None,
            "right_oae": None,
        }
        for s in p.sessions.order_by(ScreeningSession.created_at.desc()).all():
            key = f"{s.ear.lower()}_{s.test_type.lower()}"
            if entry.get(key) is None:
                res = s.abr_result if s.test_type == "ABR" else s.oae_result
                entry[key] = {
                    "session_id": s.id,
                    "session_code": s.session_code,
                    "status": s.status,
                    "is_simulated": s.is_simulated,
                    "signal_quality": res.signal_quality if res else "NO_DATA",
                    "interpretation_status": res.interpretation_status if res else "PENDING_REVIEW",
                    "snr": res.snr if res else None,
                    "reviewer_notes": res.reviewer_notes if res else "",
                    "technical_notes": s.technical_notes or "",
                    "created_at": s.created_at.isoformat() if s.created_at else None,
                }
        rows.append(entry)
    return api_ok(rows)

