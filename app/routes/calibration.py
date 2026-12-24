"""Calibration metadata API (never invents default measured values)."""

from __future__ import annotations

from datetime import datetime

from flask import Blueprint
from flask_login import current_user, login_required

from app.extensions import db
from app.models import (
    CALIBRATION_STATUSES,
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    TEST_TYPES,
    CalibrationRecord,
    utcnow,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit

calibration_bp = Blueprint("calibration", __name__)


def _get_or_init(modality: str) -> CalibrationRecord:
    rec = CalibrationRecord.query.filter_by(modality=modality).first()
    if rec is None:
        rec = CalibrationRecord(modality=modality, status="NOT_CALIBRATED")
        db.session.add(rec)
        db.session.commit()
    return rec


@calibration_bp.route("/api/v1/calibration", methods=["GET"])
@login_required
def list_calibrations():
    abr = _get_or_init("ABR")
    oae = _get_or_init("OAE")
    return api_ok({"ABR": abr.to_dict(), "OAE": oae.to_dict()})


@calibration_bp.route("/api/v1/calibration/<string:modality>", methods=["GET"])
@login_required
def get_calibration(modality: str):
    mod = modality.upper()
    if mod not in TEST_TYPES:
        return api_error("Modality must be ABR or OAE.", 400)
    return api_ok(_get_or_init(mod).to_dict())


@calibration_bp.route("/api/v1/calibration/<string:modality>", methods=["PUT"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def update_calibration(modality: str):
    mod = modality.upper()
    if mod not in TEST_TYPES:
        return api_error("Modality must be ABR or OAE.", 400)
    data = json_body()
    rec = _get_or_init(mod)

    status = str(data.get("status", rec.status)).upper().strip()
    if status not in CALIBRATION_STATUSES:
        return api_error(f"Invalid calibration status. Allowed: {', '.join(CALIBRATION_STATUSES)}", 400)

    def _opt_float(key: str):
        if key not in data:
            return getattr(rec, key)
        val = data[key]
        if val in (None, ""):
            return None
        f = float(val)
        return f

    try:
        rec.adc_ref_voltage_v = _opt_float("adc_ref_voltage_v")
        rec.afe_gain = _opt_float("afe_gain")
        rec.offset_correction = _opt_float("offset_correction")
        rec.verified_sample_rate_hz = _opt_float("verified_sample_rate_hz")
        rec.timing_error_pct = _opt_float("timing_error_pct")
        rec.mic_sensitivity_mv_pa = _opt_float("mic_sensitivity_mv_pa")
        rec.reference_spl_db = _opt_float("reference_spl_db")
        if "adc_resolution_bits" in data:
            rec.adc_resolution_bits = int(data["adc_resolution_bits"]) if data["adc_resolution_bits"] not in (None, "") else None
    except (ValueError, TypeError):
        return api_error("Calibration numeric parameters must be valid numbers.", 400)

    # Enforce strict integrity: cannot mark CALIBRATED without actual instrument measurements
    if status == "CALIBRATED":
        instrument_id = str(data.get("instrument_id", rec.instrument_id or "")).strip()
        if not instrument_id:
            return api_error("instrument_id is required to mark a modality CALIBRATED.", 400)
        if mod == "ABR" and (not rec.adc_ref_voltage_v or not rec.afe_gain or not rec.adc_resolution_bits):
            return api_error("ABR CALIBRATED status requires adc_ref_voltage_v, adc_resolution_bits, and afe_gain.", 400)
        if mod == "OAE" and (not rec.mic_sensitivity_mv_pa or rec.reference_spl_db is None):
            return api_error("OAE CALIBRATED status requires mic_sensitivity_mv_pa and reference_spl_db.", 400)
        rec.calibrated_by = current_user.id
        rec.calibrated_at = utcnow()

    if "instrument_id" in data:
        rec.instrument_id = str(data["instrument_id"]).strip()[:120] or None
    if "frequency_response_notes" in data:
        rec.frequency_response_notes = str(data["frequency_response_notes"]).strip() or None
    if "notes" in data:
        rec.notes = str(data["notes"]).strip() or None
    if "expires_at" in data:
        raw_exp = data["expires_at"]
        if raw_exp in (None, ""):
            rec.expires_at = None
        else:
            try:
                rec.expires_at = datetime.fromisoformat(str(raw_exp).strip().replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                return api_error("Invalid expires_at ISO date format.", 400)

    rec.status = status
    db.session.commit()
    log_audit("CALIBRATION_UPDATED", "CalibrationRecord", rec.id, {"modality": mod, "status": rec.effective_status()})
    return api_ok(rec.to_dict())

