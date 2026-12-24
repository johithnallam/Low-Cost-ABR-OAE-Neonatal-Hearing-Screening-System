"""Patient history and Waveform Analysis Workstation APIs."""

from __future__ import annotations

from flask import Blueprint, Response, request
from flask_login import login_required

from app.extensions import db
from app.models import (
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    Patient,
    Report,
    ScreeningSession,
    WaveformMetadata,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit
from app.services.signal_processing import apply_processing_pipeline, compute_fft_spectrum, compute_signal_metrics
from app.services.waveform_service import load_waveform_csv, save_waveform_csv, waveform_csv_content

history_bp = Blueprint("history", __name__)


@history_bp.route("/api/v1/history/<int:patient_id>", methods=["GET"])
@login_required
def get_patient_history(patient_id: int):
    patient = db.session.get(Patient, patient_id)
    if not patient:
        return api_error("Patient not found.", 404, "NOT_FOUND")

    test_type = request.args.get("test_type", "").strip().upper()
    search = request.args.get("search", "").strip().lower()
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()

    q = patient.sessions
    if test_type in ("ABR", "OAE"):
        q = q.filter_by(test_type=test_type)
    if date_from:
        q = q.filter(ScreeningSession.created_at >= date_from)
    if date_to:
        q = q.filter(ScreeningSession.created_at <= date_to + "T23:59:59")

    sessions = q.order_by(ScreeningSession.created_at.desc()).all()
    if search:
        sessions = [
            s
            for s in sessions
            if search in s.session_code.lower()
            or search in (s.technical_notes or "").lower()
            or search in s.ear.lower()
        ]

    reports = [r.to_dict() for r in patient.reports.order_by(Report.created_at.desc()).all()]
    return api_ok(
        {
            "patient": patient.to_dict(include_sensitive=False, include_counts=True),
            "sessions": [s.to_dict(include_details=True) for s in sessions],
            "reports": reports,
        }
    )


@history_bp.route("/api/v1/waveforms", methods=["GET"])
@login_required
def list_waveforms():
    test_type = request.args.get("test_type", "").strip().upper()
    ear = request.args.get("ear", "").strip().upper()
    patient_id = request.args.get("patient_id", type=int)

    q = WaveformMetadata.query.join(ScreeningSession)
    if test_type in ("ABR", "OAE"):
        q = q.filter(ScreeningSession.test_type == test_type)
    if ear in ("LEFT", "RIGHT"):
        q = q.filter(ScreeningSession.ear == ear)
    if patient_id:
        q = q.filter(ScreeningSession.patient_id == patient_id)

    rows = q.order_by(WaveformMetadata.created_at.desc()).limit(200).all()
    return api_ok([w.to_dict() for w in rows])


@history_bp.route("/api/v1/waveforms/<int:waveform_id>", methods=["GET"])
@login_required
def get_waveform_data(waveform_id: int):
    meta = db.session.get(WaveformMetadata, waveform_id)
    if not meta:
        return api_error("Waveform not found.", 404, "NOT_FOUND")
    try:
        loaded = load_waveform_csv(meta)
    except (FileNotFoundError, ValueError) as exc:
        return api_error(str(exc), 404, "FILE_MISSING")

    metrics = compute_signal_metrics(loaded["samples"], meta.sample_rate)
    spectrum = compute_fft_spectrum(loaded["samples"], meta.sample_rate) if len(loaded["samples"]) >= 8 else None
    loaded["metrics"] = metrics
    loaded["spectrum"] = spectrum
    return api_ok(loaded)


@history_bp.route("/api/v1/waveforms/<int:waveform_id>/process", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def process_waveform(waveform_id: int):
    """Apply a documented processing operation and save as a NEW file (never overwrites raw!)."""
    meta = db.session.get(WaveformMetadata, waveform_id)
    if not meta:
        return api_error("Waveform not found.", 404, "NOT_FOUND")
    data = json_body()
    mode = str(data.get("mode", "BASELINE_CORRECTED")).upper()
    low_hz = float(data.get("low_hz", 30.0))
    high_hz = float(data.get("high_hz", 300.0))
    window_size = int(data.get("window_size", 5))
    save_copy = bool(data.get("save", False))

    try:
        loaded = load_waveform_csv(meta)
        processed, params = apply_processing_pipeline(
            loaded["samples"], meta.sample_rate, mode, low_hz=low_hz, high_hz=high_hz, window_size=window_size
        )
    except (FileNotFoundError, ValueError) as exc:
        return api_error(str(exc), 400)

    metrics = compute_signal_metrics(processed, meta.sample_rate)
    saved_meta = None
    if save_copy:
        saved_meta = save_waveform_csv(
            session=meta.session,
            samples=processed,
            sample_rate=meta.sample_rate,
            waveform_type=mode,
            amplitude_unit=meta.amplitude_unit,
            processing_parameters=params,
            parent_waveform_id=meta.id,
            is_simulated=meta.is_simulated,
            time_axis=loaded["times_ms"],
        )
        log_audit("WAVEFORM_PROCESSED", "WaveformMetadata", saved_meta.id, {"parent_id": meta.id, "mode": mode})

    return api_ok(
        {
            "parent_waveform": meta.to_dict(),
            "saved_waveform": saved_meta.to_dict() if saved_meta else None,
            "mode": mode,
            "processing_parameters": params,
            "times_ms": loaded["times_ms"],
            "samples": processed,
            "metrics": metrics,
        }
    )


@history_bp.route("/api/v1/waveforms/<int:waveform_id>/export", methods=["GET"])
@login_required
def export_waveform_csv(waveform_id: int):
    meta = db.session.get(WaveformMetadata, waveform_id)
    if not meta:
        return api_error("Waveform not found.", 404, "NOT_FOUND")
    try:
        content = waveform_csv_content(meta)
    except (FileNotFoundError, ValueError) as exc:
        return api_error(str(exc), 404)
    fname = f"neuroscan_{meta.session.session_code}_{meta.waveform_type}_{meta.id}.csv"
    log_audit("WAVEFORM_EXPORTED", "WaveformMetadata", meta.id, {"filename": fname})
    return Response(
        content,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@history_bp.route("/api/v1/waveforms/compare", methods=["POST"])
@login_required
def compare_waveforms():
    data = json_body()
    ids = data.get("ids", [])
    if not isinstance(ids, list) or not ids or len(ids) > 6:
        return api_error("Provide between 1 and 6 waveform IDs to compare.", 400)
    series = []
    for wid in ids:
        meta = db.session.get(WaveformMetadata, int(wid))
        if not meta:
            continue
        try:
            loaded = load_waveform_csv(meta)
        except (FileNotFoundError, ValueError):
            continue
        loaded["metrics"] = compute_signal_metrics(loaded["samples"], meta.sample_rate)
        series.append(loaded)
    return api_ok({"series": series})
