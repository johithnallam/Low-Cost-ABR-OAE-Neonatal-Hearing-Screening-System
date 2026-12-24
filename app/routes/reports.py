"""PDF report generation, listing, preview, download, and reviewer approval APIs."""

from __future__ import annotations

from flask import Blueprint, send_file
from flask_login import current_user, login_required

from app.extensions import db
from app.models import (
    REPORT_REVIEW_STATUSES,
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    ROLE_REVIEWER,
    Patient,
    Report,
    ScreeningSession,
    utcnow,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit
from app.services.report_service import generate_pdf_report, resolve_report_path

reports_bp = Blueprint("reports", __name__)


@reports_bp.route("/api/v1/reports", methods=["GET"])
@login_required
def list_reports():
    reports = Report.query.order_by(Report.created_at.desc()).limit(200).all()
    return api_ok([r.to_dict() for r in reports])


@reports_bp.route("/api/v1/reports/generate", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def create_report():
    data = json_body()
    patient_id = data.get("patient_id")
    session_id = data.get("session_id")
    observations = str(data.get("observations", "")).strip()
    technical_remarks = str(data.get("technical_remarks", "")).strip()

    patient = db.session.get(Patient, int(patient_id)) if patient_id else None
    session = db.session.get(ScreeningSession, int(session_id)) if session_id else None

    if session and not patient:
        patient = session.patient
    if not patient:
        return api_error("Valid patient_id (or session_id) is required.", 400)
    if session and session.patient_id != patient.id:
        return api_error("Session does not belong to the specified patient.", 400)

    try:
        report = generate_pdf_report(
            patient=patient,
            generated_by=current_user,
            session=session,
            observations=observations,
            technical_remarks=technical_remarks,
        )
    except Exception:
        return api_error("Failed to generate PDF report.", 500, "REPORT_ERROR")

    log_audit(
        "REPORT_GENERATED",
        "Report",
        report.id,
        {"report_code": report.report_code, "patient_code": patient.patient_code},
    )
    return api_ok(report.to_dict(), 201)


@reports_bp.route("/api/v1/reports/<int:report_id>", methods=["GET"])
@login_required
def get_report(report_id: int):
    report = db.session.get(Report, report_id)
    if not report:
        return api_error("Report not found.", 404, "NOT_FOUND")
    return api_ok(report.to_dict())


@reports_bp.route("/api/v1/reports/<int:report_id>/download", methods=["GET"])
@login_required
def download_report(report_id: int):
    report = db.session.get(Report, report_id)
    if not report:
        return api_error("Report not found.", 404, "NOT_FOUND")
    try:
        path = resolve_report_path(report)
    except ValueError:
        return api_error("Invalid report file path.", 403)
    if not path.exists():
        return api_error("Report PDF file not found on disk.", 404)
    log_audit("REPORT_DOWNLOADED", "Report", report.id, {"report_code": report.report_code})
    return send_file(path, as_attachment=True, download_name=f"{report.report_code}.pdf", mimetype="application/pdf")


@reports_bp.route("/api/v1/reports/<int:report_id>/preview", methods=["GET"])
@login_required
def preview_report(report_id: int):
    report = db.session.get(Report, report_id)
    if not report:
        return api_error("Report not found.", 404, "NOT_FOUND")
    try:
        path = resolve_report_path(report)
    except ValueError:
        return api_error("Invalid report file path.", 403)
    if not path.exists():
        return api_error("Report PDF file not found on disk.", 404)
    return send_file(path, as_attachment=False, mimetype="application/pdf")


@reports_bp.route("/api/v1/reports/<int:report_id>/review", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_REVIEWER)
def review_report(report_id: int):
    report = db.session.get(Report, report_id)
    if not report:
        return api_error("Report not found.", 404, "NOT_FOUND")
    data = json_body()
    status = str(data.get("review_status", "")).strip().upper()
    comments = str(data.get("review_comments", "")).strip()
    if status not in REPORT_REVIEW_STATUSES:
        return api_error(f"review_status must be one of {', '.join(REPORT_REVIEW_STATUSES)}.", 400)

    report.review_status = status
    report.review_comments = comments or report.review_comments
    report.reviewed_by = current_user.id
    report.reviewed_at = utcnow()
    db.session.commit()

    log_audit("REPORT_REVIEWED", "Report", report.id, {"report_code": report.report_code, "status": status})
    return api_ok(report.to_dict())

