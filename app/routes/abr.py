"""ABR monitoring, live SSE streaming, waveform recording, and Wave I/III/V annotation APIs."""

from __future__ import annotations

import json
import queue

from flask import Blueprint, Response, current_app, request, stream_with_context
from flask_login import current_user, login_required

from app.extensions import db
from app.models import (
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    ROLE_REVIEWER,
    ABRResult,
    CalibrationRecord,
    ScreeningSession,
    WaveAnnotation,
    WaveformMetadata,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit
from app.services.signal_processing import apply_processing_pipeline, assess_abr_quality, compute_signal_metrics
from app.services.waveform_service import load_waveform_csv, save_waveform_csv

abr_bp = Blueprint("abr", __name__)


@abr_bp.route("/api/v1/abr/data", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def post_abr_data():
    """Ingest ABR sample batch for a session and optionally store as immutable raw CSV."""
    data = json_body()
    session_id = data.get("session_id")
    samples = data.get("samples")
    sample_rate = float(data.get("sample_rate_hz", 1000.0))
    unit = str(data.get("amplitude_unit", "uV")).strip()[:20]
    is_simulated = bool(data.get("is_simulated", False))

    if not session_id:
        return api_error("session_id is required.", 400)
    s = db.session.get(ScreeningSession, int(session_id))
    if not s or s.test_type != "ABR":
        return api_error("Valid ABR session_id is required.", 404)

    if not isinstance(samples, list) or len(samples) == 0:
        return api_error("samples must be a non-empty array of numeric values.", 400)
    try:
        clean_samples = [float(v) for v in samples]
    except (ValueError, TypeError):
        return api_error("All ABR samples must be numeric.", 400)
    if sample_rate <= 0 or sample_rate > 250000:
        return api_error("Invalid sample_rate_hz.", 400)

    meta = save_waveform_csv(
        session=s,
        samples=clean_samples,
        sample_rate=sample_rate,
        waveform_type="RAW",
        amplitude_unit=unit,
        processing_parameters={"source": "API_ABR_DATA", "is_simulated": is_simulated},
        is_simulated=is_simulated,
    )

    metrics = compute_signal_metrics(clean_samples, sample_rate)
    if not s.abr_result:
        s.abr_result = ABRResult(session_id=s.id)
    s.abr_result.sample_rate = sample_rate
    s.abr_result.response_count = (s.abr_result.response_count or 0) + len(clean_samples)
    s.abr_result.noise_level = metrics["noise_level"]
    s.abr_result.snr = metrics["snr_db"]
    s.abr_result.signal_quality = "SIMULATED" if (is_simulated or s.is_simulated) else metrics["signal_quality"]
    if is_simulated:
        s.is_simulated = True
    db.session.commit()

    log_audit("ABR_WAVEFORM_SAVED", "WaveformMetadata", meta.id, {"session_code": s.session_code, "samples": len(clean_samples), "is_simulated": is_simulated})
    return api_ok({"waveform": meta.to_dict(), "metrics": metrics, "result": s.abr_result.to_dict()}, 201)


@abr_bp.route("/api/v1/abr/live", methods=["GET"])
@login_required
def get_abr_live():
    """Return latest bounded ABR ring buffer snapshot, quality metrics, and calibration status."""
    limit = min(2000, max(1, request.args.get("limit", 500, type=int)))
    sm = current_app.extensions["serial_manager"]
    samples = sm.get_buffer("ABR", limit=limit)
    status = sm.get_status()
    values = [p["sample_value"] for p in samples]
    sr = samples[-1]["sample_rate_hz"] if samples else 1000.0
    abr_stats = status.get("abr_stats", {})
    metrics = (
        assess_abr_quality(
            values,
            sr,
            avg_count=abr_stats.get("avg_count", 0),
            artifact_rejected=abr_stats.get("artifact_rejected", 0),
        )
        if values
        else None
    )
    cal = CalibrationRecord.query.filter_by(modality="ABR").first()
    return api_ok(
        {
            "samples": samples,
            "metrics": metrics,
            "hardware": status,
            "calibration": cal.to_dict() if cal else {"modality": "ABR", "status": "NOT_CALIBRATED", "is_valid": False},
            "has_data": len(samples) > 0,
            "message": None if samples else "WAITING FOR HARDWARE DATA",
        }
    )


@abr_bp.route("/api/v1/abr/stream", methods=["GET"])
@login_required
def stream_abr_sse():
    """Server-Sent Events stream pushing genuine STM32 (or explicitly flagged demo) ABR samples."""
    sm = current_app.extensions["serial_manager"]
    q = sm.subscribe("ABR")

    def event_stream():
        try:
            yield f"event: status\ndata: {json.dumps(sm.get_status())}\n\n"
            while True:
                try:
                    pkt = q.get(timeout=5.0)
                    yield f"event: sample\ndata: {json.dumps(pkt)}\n\n"
                except queue.Empty:
                    yield f"event: heartbeat\ndata: {json.dumps({'status': sm.get_status()['status']})}\n\n"
        except GeneratorExit:
            pass
        finally:
            sm.unsubscribe("ABR", q)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@abr_bp.route("/api/v1/abr/results/<int:session_id>", methods=["GET"])
@login_required
def get_abr_results(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s or s.test_type != "ABR":
        return api_error("ABR session not found.", 404, "NOT_FOUND")
    waveforms = [w.to_dict() for w in s.waveforms.order_by(WaveformMetadata.created_at.desc()).all()]
    annotations = [a.to_dict() for a in s.annotations.order_by(WaveAnnotation.wave_label).all()]
    return api_ok(
        {
            "session": s.to_dict(),
            "result": s.abr_result.to_dict() if s.abr_result else None,
            "waveforms": waveforms,
            "annotations": annotations,
        }
    )


@abr_bp.route("/api/v1/abr/results/<int:session_id>", methods=["PUT"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def update_abr_config(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s or s.test_type != "ABR":
        return api_error("ABR session not found.", 404, "NOT_FOUND")
    data = json_body()
    res = s.abr_result or ABRResult(session_id=s.id)
    if not s.abr_result:
        db.session.add(res)

    for fld in ("stimulus_type", "stimulus_unit"):
        if fld in data and data[fld] is not None:
            setattr(res, fld, str(data[fld]).strip()[:40])
    for fld in ("stimulus_intensity", "repetition_rate", "sample_rate", "test_duration_s"):
        if fld in data and data[fld] not in (None, ""):
            try:
                setattr(res, fld, float(data[fld]))
            except (ValueError, TypeError):
                return api_error(f"{fld} must be numeric.", 400)
    if "averaging_count" in data and data["averaging_count"] not in (None, ""):
        res.averaging_count = max(0, int(data["averaging_count"]))
    if "response_count" in data and data["response_count"] not in (None, ""):
        res.response_count = max(0, int(data["response_count"]))
    db.session.commit()
    return api_ok(res.to_dict())


@abr_bp.route("/api/v1/abr/save-waveform", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def save_live_abr_waveform():
    """Persist current bounded live ABR buffer to an immutable raw CSV tied to a session."""
    data = json_body()
    session_id = data.get("session_id")
    mode = str(data.get("mode", "RAW")).upper()
    s = db.session.get(ScreeningSession, int(session_id)) if session_id else None
    if not s or s.test_type != "ABR":
        return api_error("Valid ABR session_id is required.", 400)

    sm = current_app.extensions["serial_manager"]
    buffer = sm.get_buffer("ABR", limit=2000)
    if not buffer:
        return api_error("NO HARDWARE DATA AVAILABLE to save.", 400, "NO_DATA")

    raw_vals = [float(p["sample_value"]) for p in buffer]
    sample_rate = float(buffer[-1]["sample_rate_hz"])
    is_sim = any(bool(p.get("is_simulated")) for p in buffer)

    raw_meta = save_waveform_csv(
        session=s,
        samples=raw_vals,
        sample_rate=sample_rate,
        waveform_type="RAW",
        amplitude_unit=buffer[-1].get("unit", "uV"),
        processing_parameters={"source": "SIMULATED_DEMO" if is_sim else "STM32_SERIAL", "packet_count": len(buffer)},
        is_simulated=is_sim,
    )

    derived_meta = None
    if mode != "RAW":
        processed_vals, params = apply_processing_pipeline(raw_vals, sample_rate, mode)
        derived_meta = save_waveform_csv(
            session=s,
            samples=processed_vals,
            sample_rate=sample_rate,
            waveform_type=mode,
            amplitude_unit=buffer[-1].get("unit", "uV"),
            processing_parameters=params,
            parent_waveform_id=raw_meta.id,
            is_simulated=is_sim,
        )

    metrics = compute_signal_metrics(raw_vals, sample_rate)
    if not s.abr_result:
        s.abr_result = ABRResult(session_id=s.id)
    s.abr_result.sample_rate = sample_rate
    s.abr_result.response_count = len(raw_vals)
    s.abr_result.noise_level = metrics["noise_level"]
    s.abr_result.snr = metrics["snr_db"]
    s.abr_result.signal_quality = "SIMULATED" if is_sim else metrics["signal_quality"]
    if is_sim:
        s.is_simulated = True
    db.session.commit()

    log_audit("ABR_BUFFER_CAPTURED", "ScreeningSession", s.id, {"waveform_id": raw_meta.id, "samples": len(raw_vals), "is_simulated": is_sim})
    return api_ok(
        {
            "raw_waveform": raw_meta.to_dict(),
            "processed_waveform": derived_meta.to_dict() if derived_meta else None,
            "metrics": metrics,
        },
        201,
    )


@abr_bp.route("/api/v1/abr/annotations", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER, ROLE_REVIEWER)
def add_wave_annotation():
    """Manual researcher/reviewer annotation for ABR Wave I, III, or V (never auto-claimed)."""
    data = json_body()
    session_id = data.get("session_id")
    wave_label = str(data.get("wave_label", "")).strip().upper()
    notes = str(data.get("notes", "")).strip()

    if wave_label not in ("I", "III", "V"):
        return api_error("wave_label must be 'I', 'III', or 'V'.", 400)
    s = db.session.get(ScreeningSession, int(session_id)) if session_id else None
    if not s or s.test_type != "ABR":
        return api_error("Valid ABR session_id is required.", 404)

    try:
        latency_ms = float(data["latency_ms"])
        amplitude_uv = float(data["amplitude_uv"])
    except (KeyError, ValueError, TypeError):
        return api_error("Numeric latency_ms and amplitude_uv are required.", 400)

    ann = WaveAnnotation(
        session_id=s.id,
        wave_label=wave_label,
        latency_ms=latency_ms,
        amplitude_uv=amplitude_uv,
        notes=notes or None,
        reviewer_id=current_user.id,
    )
    db.session.add(ann)
    db.session.commit()
    log_audit("ABR_WAVE_ANNOTATED", "WaveAnnotation", ann.id, {"session_code": s.session_code, "wave": wave_label, "latency_ms": latency_ms})
    return api_ok(ann.to_dict(), 201)


@abr_bp.route("/api/v1/abr/annotations/<int:ann_id>", methods=["DELETE"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER, ROLE_REVIEWER)
def delete_wave_annotation(ann_id: int):
    ann = db.session.get(WaveAnnotation, ann_id)
    if not ann:
        return api_error("Annotation not found.", 404)
    db.session.delete(ann)
    db.session.commit()
    log_audit("ABR_ANNOTATION_DELETED", "WaveAnnotation", ann_id)
    return api_ok({"deleted": ann_id})


@abr_bp.route("/api/v1/abr/waveform/<int:waveform_id>/mode", methods=["GET"])
@login_required
def get_abr_waveform_mode(waveform_id: int):
    """Return a saved waveform transformed into RAW / FILTERED / AVERAGED / BASELINE_CORRECTED."""
    meta = db.session.get(WaveformMetadata, waveform_id)
    if not meta:
        return api_error("Waveform not found.", 404)
    mode = request.args.get("mode", "RAW").upper()
    low_hz = request.args.get("low_hz", 30.0, type=float)
    high_hz = request.args.get("high_hz", 300.0, type=float)
    window = request.args.get("window", 5, type=int)

    loaded = load_waveform_csv(meta)
    try:
        transformed, params = apply_processing_pipeline(
            loaded["samples"], meta.sample_rate, mode, low_hz=low_hz, high_hz=high_hz, window_size=window
        )
    except ValueError as exc:
        return api_error(str(exc), 400)
    metrics = compute_signal_metrics(transformed, meta.sample_rate)
    return api_ok(
        {
            "metadata": loaded["metadata"],
            "mode": mode,
            "processing_parameters": params,
            "times_ms": loaded["times_ms"],
            "samples": transformed,
            "metrics": metrics,
            "checksum_valid": loaded["checksum_valid"],
        }
    )
