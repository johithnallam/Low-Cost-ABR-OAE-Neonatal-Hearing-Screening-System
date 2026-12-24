"""Page routes for all 15 NEUROSCAN sidebar sections + dashboard, audit, and settings APIs."""

from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, current_app, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app.extensions import db
from app.models import (
    ROLE_ADMIN,
    AuditLog,
    Patient,
    Report,
    ScreeningSession,
    SystemSetting,
    WaveformMetadata,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
def root():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.overview"))
    return redirect(url_for("auth.login_page"))


@dashboard_bp.route("/dashboard")
@login_required
def overview():
    return render_template("dashboard.html", active_page="dashboard")


@dashboard_bp.route("/patients/register")
@login_required
def patient_register_page():
    return render_template("patients.html", active_page="register", open_register=True)


@dashboard_bp.route("/patients")
@login_required
def patients_page():
    return render_template("patients.html", active_page="patients", open_register=False)


@dashboard_bp.route("/patients/<int:patient_id>")
@login_required
def patient_detail_page(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return render_template("error.html", code=404, message="Patient record not found."), 404
    return render_template("patient_detail.html", active_page="patients", patient=patient)


@dashboard_bp.route("/abr")
@login_required
def abr_page():
    return render_template("abr.html", active_page="abr")


@dashboard_bp.route("/oae")
@login_required
def oae_page():
    return render_template("oae.html", active_page="oae")


@dashboard_bp.route("/sessions")
@login_required
def sessions_page():
    return render_template("sessions.html", active_page="sessions")


@dashboard_bp.route("/results")
@login_required
def results_page():
    return render_template("results.html", active_page="results")


@dashboard_bp.route("/analysis")
@login_required
def analysis_page():
    return render_template("analysis.html", active_page="analysis")


@dashboard_bp.route("/history")
@login_required
def history_page():
    return render_template("history.html", active_page="history")


@dashboard_bp.route("/reports")
@login_required
def reports_page():
    return render_template("reports.html", active_page="reports")


@dashboard_bp.route("/hardware")
@login_required
def hardware_page():
    return render_template("hardware.html", active_page="hardware")


@dashboard_bp.route("/users")
@login_required
def users_page():
    if not current_user.has_role(ROLE_ADMIN):
        return render_template("error.html", code=403, message="Administrator access required."), 403
    return render_template("users.html", active_page="users")


@dashboard_bp.route("/audit-logs")
@login_required
def audit_logs_page():
    if not current_user.has_role(ROLE_ADMIN):
        return render_template("error.html", code=403, message="Administrator access required."), 403
    return render_template("audit.html", active_page="audit")


@dashboard_bp.route("/settings")
@login_required
def settings_page():
    return render_template("settings.html", active_page="settings")


# ------------------------------------------------------------------
# Dashboard Statistics & Activity APIs (100% SQLite-backed)
# ------------------------------------------------------------------
@dashboard_bp.route("/api/v1/dashboard/statistics", methods=["GET"])
@login_required
def api_statistics():
    total_patients = Patient.query.filter(Patient.archived_at.is_(None)).count()
    total_abr = ScreeningSession.query.filter_by(test_type="ABR").count()
    total_oae = ScreeningSession.query.filter_by(test_type="OAE").count()
    completed = ScreeningSession.query.filter_by(status="COMPLETED").count()
    pending = ScreeningSession.query.filter(
        ScreeningSession.status.in_(["CREATED", "ACTIVE", "PAUSED"])
    ).count()
    total_waveforms = WaveformMetadata.query.count()
    total_reports = Report.query.count()

    # Daily screening activity for last 14 days
    today = date.today()
    start_day = today - timedelta(days=13)
    daily_labels = [(start_day + timedelta(days=i)).isoformat() for i in range(14)]
    daily_abr = {d: 0 for d in daily_labels}
    daily_oae = {d: 0 for d in daily_labels}

    recent_sessions = ScreeningSession.query.filter(
        ScreeningSession.created_at >= datetime.combine(start_day, datetime.min.time())
    ).all()
    for s in recent_sessions:
        key = s.created_at.date().isoformat()
        if key in daily_abr:
            if s.test_type == "ABR":
                daily_abr[key] += 1
            else:
                daily_oae[key] += 1

    # Monthly screening statistics (last 6 months)
    month_buckets: list[str] = []
    cur = today.replace(day=1)
    for _ in range(6):
        month_buckets.append(cur.strftime("%Y-%m"))
        cur = (cur - timedelta(days=1)).replace(day=1)
    month_buckets.reverse()
    monthly_counts = {m: 0 for m in month_buckets}
    for s in ScreeningSession.query.all():
        mk = s.created_at.strftime("%Y-%m")
        if mk in monthly_counts:
            monthly_counts[mk] += 1

    # Latest ABR & OAE sessions for monitoring cards
    latest_abr = (
        ScreeningSession.query.filter_by(test_type="ABR")
        .order_by(ScreeningSession.created_at.desc())
        .first()
    )
    latest_oae = (
        ScreeningSession.query.filter_by(test_type="OAE")
        .order_by(ScreeningSession.created_at.desc())
        .first()
    )

    sm = current_app.extensions["serial_manager"]
    hw = sm.get_status()

    return api_ok(
        {
            "totals": {
                "patients": total_patients,
                "abr_sessions": total_abr,
                "oae_sessions": total_oae,
                "completed_sessions": completed,
                "pending_sessions": pending,
                "waveforms": total_waveforms,
                "reports": total_reports,
            },
            "daily": {
                "labels": daily_labels,
                "abr": [daily_abr[d] for d in daily_labels],
                "oae": [daily_oae[d] for d in daily_labels],
            },
            "monthly": {
                "labels": month_buckets,
                "totals": [monthly_counts[m] for m in month_buckets],
            },
            "latest_abr": latest_abr.to_dict(include_details=True) if latest_abr else None,
            "latest_oae": latest_oae.to_dict(include_details=True) if latest_oae else None,
            "hardware": hw,
        }
    )


@dashboard_bp.route("/api/v1/dashboard/recent-activity", methods=["GET"])
@login_required
def api_recent_activity():
    sessions = (
        ScreeningSession.query.order_by(ScreeningSession.created_at.desc()).limit(10).all()
    )
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(10).all()
    return api_ok(
        {
            "sessions": [s.to_dict() for s in sessions],
            "audit_events": [l.to_dict() for l in logs] if current_user.has_role(ROLE_ADMIN) else [],
        }
    )


# ------------------------------------------------------------------
# Audit Logs API (Admin only)
# ------------------------------------------------------------------
@dashboard_bp.route("/api/v1/audit-logs", methods=["GET"])
@login_required
@roles_required(ROLE_ADMIN)
def api_audit_logs():
    action = request.args.get("action", "").strip()
    entity_type = request.args.get("entity_type", "").strip()
    search = request.args.get("search", "").strip()
    limit = min(500, max(1, request.args.get("limit", 100, type=int)))

    q = AuditLog.query
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action}%"))
    if entity_type:
        q = q.filter(AuditLog.entity_type.ilike(f"%{entity_type}%"))
    if search:
        q = q.filter(
            (AuditLog.username_snapshot.ilike(f"%{search}%"))
            | (AuditLog.details.ilike(f"%{search}%"))
            | (AuditLog.action.ilike(f"%{search}%"))
        )
    logs = q.order_by(AuditLog.timestamp.desc()).limit(limit).all()
    return api_ok([l.to_dict() for l in logs])


# ------------------------------------------------------------------
# System Settings & Backup APIs
# ------------------------------------------------------------------
DEFAULT_SETTINGS = {
    "app_name": ("NEUROSCAN", "application"),
    "research_centre": ("NS-LAB-01", "application"),
    "date_format": ("YYYY-MM-DD", "application"),
    "default_time_window_ms": ("20", "application"),
    "serial_baud_rate": ("115200", "hardware"),
    "serial_timeout_s": ("1.0", "hardware"),
    "serial_auto_reconnect": ("true", "hardware"),
    "serial_default_port": ("", "hardware"),
}


def get_settings_map() -> dict[str, dict]:
    existing = {s.key: s for s in SystemSetting.query.all()}
    out: dict[str, dict] = {}
    for key, (default_val, category) in DEFAULT_SETTINGS.items():
        if key in existing:
            out[key] = existing[key].to_dict()
        else:
            out[key] = {"key": key, "value": default_val, "category": category, "updated_at": None}
    return out


@dashboard_bp.route("/api/v1/settings", methods=["GET"])
@login_required
def api_get_settings():
    return api_ok(
        {
            "settings": get_settings_map(),
            "storage": {
                "database": str(current_app.config["SQLALCHEMY_DATABASE_URI"]),
                "waveforms": str(current_app.config["WAVEFORM_DIR"]),
                "processed": str(current_app.config["PROCESSED_DIR"]),
                "reports": str(current_app.config["REPORT_DIR"]),
                "backups": str(current_app.config["BACKUP_DIR"]),
            },
        }
    )


@dashboard_bp.route("/api/v1/settings", methods=["PUT"])
@login_required
@roles_required(ROLE_ADMIN)
def api_update_settings():
    data = json_body()
    updated = {}
    for key, value in data.items():
        if key not in DEFAULT_SETTINGS:
            continue
        str_val = str(value).strip()
        if key == "serial_baud_rate":
            try:
                baud = int(str_val)
            except ValueError:
                return api_error("serial_baud_rate must be an integer.", 400)
            if baud not in current_app.config["SERIAL_ALLOWED_BAUDS"]:
                return api_error("Unsupported baud rate.", 400)
        elif key == "serial_timeout_s":
            try:
                t = float(str_val)
            except ValueError:
                return api_error("serial_timeout_s must be numeric.", 400)
            if t < 0.1 or t > 10.0:
                return api_error("serial_timeout_s must be between 0.1 and 10.0.", 400)
        elif key == "default_time_window_ms":
            try:
                w = float(str_val)
            except ValueError:
                return api_error("default_time_window_ms must be numeric.", 400)
            if w <= 0 or w > 5000:
                return api_error("default_time_window_ms out of range.", 400)

        _, category = DEFAULT_SETTINGS[key]
        row = SystemSetting.query.filter_by(key=key).first()
        if row:
            row.value = str_val
            row.updated_by = current_user.id
        else:
            row = SystemSetting(key=key, value=str_val, category=category, updated_by=current_user.id)
            db.session.add(row)
        updated[key] = str_val

    db.session.commit()

    # Apply hardware settings to live SerialManager
    sm = current_app.extensions["serial_manager"]
    if "serial_baud_rate" in updated:
        sm.update_config(baud_rate=int(updated["serial_baud_rate"]))
    if "serial_timeout_s" in updated:
        sm.update_config(read_timeout=float(updated["serial_timeout_s"]))
    if "serial_auto_reconnect" in updated:
        sm.update_config(auto_reconnect=updated["serial_auto_reconnect"].lower() == "true")

    log_audit("SETTINGS_UPDATED", "SystemSetting", None, updated)
    return api_ok(get_settings_map())


@dashboard_bp.route("/api/v1/settings/backup", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN)
def api_create_backup():
    db_file = Path(current_app.config["INSTANCE_DIR"]) / "neuroscan.sqlite3"
    backup_dir = Path(current_app.config["BACKUP_DIR"])
    backup_dir.mkdir(parents=True, exist_ok=True)
    if not db_file.exists():
        return api_error("SQLite database file not found (in-memory or not yet created).", 404)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"neuroscan_backup_{stamp}.sqlite3"
    shutil.copy2(db_file, dest)
    log_audit("DATABASE_BACKUP", "System", dest.name, {"size_bytes": dest.stat().st_size})
    return api_ok({"filename": dest.name, "size_bytes": dest.stat().st_size})

