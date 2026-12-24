"""OAE monitoring, live SSE streaming, FFT frequency spectrum, and calibration-aware APIs."""

from __future__ import annotations

import json
import queue

from flask import Blueprint, Response, current_app, request, stream_with_context
from flask_login import login_required

from app.extensions import db
from app.models import (
    ROLE_ADMIN,
    ROLE_RESEARCHER,
    CalibrationRecord,
    OAEResult,
    ScreeningSession,
    WaveformMetadata,
)
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit
from app.services.signal_processing import assess_oae_quality, compute_fft_spectrum, compute_signal_metrics
from app.services.waveform_service import save_waveform_csv

oae_bp = Blueprint("oae", __name__)


@oae_bp.route("/api/v1/oae/data", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def post_oae_data():
    """Ingest OAE microphone sample array, compute documented FFT, and store raw CSV."""
    data = json_body()
    session_id = data.get("session_id")
    samples = data.get("samples")
    sample_rate = float(data.get("sample_rate_hz", 8000.0))
    unit = str(data.get("amplitude_unit", "mV")).strip()[:20]
    calibrated_ref = data.get("calibrated_ref_spl")
    is_simulated = bool(data.get("is_simulated", False))
    response_type = str(data.get("response_type", "MICROPHONE_SIGNAL")).upper()

    if response_type not in ("MICROPHONE_SIGNAL", "STIMULUS_RESPONSE", "ESTIMATED_EMISSION", "VALIDATED_OAE"):
        response_type = "MICROPHONE_SIGNAL"

    s = db.session.get(ScreeningSession, int(session_id)) if session_id else None
    if not s or s.test_type != "OAE":
        return api_error("Valid OAE session_id is required.", 404)

    if not isinstance(samples, list) or len(samples) == 0:
        return api_error("samples must be a non-empty array of numeric values.", 400)
    try:
        clean_samples = [float(v) for v in samples]
    except (ValueError, TypeError):
        return api_error("All OAE samples must be numeric.", 400)

    if calibrated_ref is not None:
        try:
            calibrated_ref = float(calibrated_ref)
        except (ValueError, TypeError):
            calibrated_ref = None

    meta = save_waveform_csv(
        session=s,
        samples=clean_samples,
        sample_rate=sample_rate,
        waveform_type="OAE_RAW",
        amplitude_unit=unit,
        processing_parameters={
            "source": "API_OAE_DATA",
            "response_type": response_type,
            "calibrated": calibrated_ref is not None,
            "is_simulated": is_simulated,
        },
        is_simulated=is_simulated,
    )

    metrics = compute_signal_metrics(clean_samples, sample_rate)
    spectrum = compute_fft_spectrum(clean_samples, sample_rate, calibrated_ref_spl=calibrated_ref)

    res = s.oae_result or OAEResult(session_id=s.id)
    if not s.oae_result:
        db.session.add(res)
    res.microphone_response = metrics["rms"]
    res.noise_floor = metrics["noise_level"]
    res.snr = metrics["snr_db"]
    res.response_type = response_type
    res.calibrated = calibrated_ref is not None
    res.signal_quality = "SIMULATED" if (is_simulated or s.is_simulated) else metrics["signal_quality"]
    if is_simulated:
        s.is_simulated = True

    # Store compact summary frequency bins (up to 64 points)
    freq_bins = []
    if spectrum["frequencies_hz"]:
        step = max(1, len(spectrum["frequencies_hz"]) // 32)
        for i in range(0, len(spectrum["frequencies_hz"]), step):
            freq_bins.append(
                {
                    "frequency_hz": spectrum["frequencies_hz"][i],
                    "magnitude": spectrum["magnitudes"][i],
                    "noise_floor": spectrum["noise_floor"][i],
                    "unit": spectrum["unit"],
                }
            )
    res.frequency_bins_json = json.dumps(freq_bins)
    db.session.commit()

    log_audit("OAE_WAVEFORM_SAVED", "WaveformMetadata", meta.id, {"session_code": s.session_code, "samples": len(clean_samples)})
    return api_ok(
        {"waveform": meta.to_dict(), "metrics": metrics, "spectrum": spectrum, "result": res.to_dict()},
        201,
    )


@oae_bp.route("/api/v1/oae/live", methods=["GET"])
@login_required
def get_oae_live():
    limit = min(2000, max(1, request.args.get("limit", 512, type=int)))
    sm = current_app.extensions["serial_manager"]
    samples = sm.get_buffer("OAE", limit=limit)
    status = sm.get_status()
    values = [p["sample_value"] for p in samples]
    sr = samples[-1]["sample_rate_hz"] if samples else 8000.0
    cal = CalibrationRecord.query.filter_by(modality="OAE").first()
    cal_ref = cal.reference_spl_db if (cal and cal.is_valid_calibrated()) else None
    metrics = (
        assess_oae_quality(values, sr, calibrated_ref_spl=cal_ref)
        if values
        else None
    )
    spectrum = compute_fft_spectrum(values, sr, calibrated_ref_spl=cal_ref) if len(values) >= 8 else None
    return api_ok(
        {
            "samples": samples,
            "metrics": metrics,
            "spectrum": spectrum,
            "hardware": status,
            "calibration": cal.to_dict() if cal else {"modality": "OAE", "status": "NOT_CALIBRATED", "is_valid": False},
            "has_data": len(samples) > 0,
            "message": None if samples else "WAITING FOR HARDWARE DATA",
        }
    )


@oae_bp.route("/api/v1/oae/stream", methods=["GET"])
@login_required
def stream_oae_sse():
    sm = current_app.extensions["serial_manager"]
    q = sm.subscribe("OAE")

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
            sm.unsubscribe("OAE", q)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@oae_bp.route("/api/v1/oae/results/<int:session_id>", methods=["GET"])
@login_required
def get_oae_results(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s or s.test_type != "OAE":
        return api_error("OAE session not found.", 404, "NOT_FOUND")
    waveforms = [w.to_dict() for w in s.waveforms.order_by(WaveformMetadata.created_at.desc()).all()]
    return api_ok(
        {
            "session": s.to_dict(),
            "result": s.oae_result.to_dict() if s.oae_result else None,
            "waveforms": waveforms,
        }
    )


@oae_bp.route("/api/v1/oae/results/<int:session_id>", methods=["PUT"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def update_oae_config(session_id: int):
    s = db.session.get(ScreeningSession, session_id)
    if not s or s.test_type != "OAE":
        return api_error("OAE session not found.", 404, "NOT_FOUND")
    data = json_body()
    res = s.oae_result or OAEResult(session_id=s.id)
    if not s.oae_result:
        db.session.add(res)

    for fld in ("stimulus_type", "stimulus_frequency", "microphone_status", "response_type"):
        if fld in data and data[fld] is not None:
            setattr(res, fld, str(data[fld]).strip()[:120])
    for fld in ("stimulus_intensity", "test_duration_s"):
        if fld in data and data[fld] not in (None, ""):
            try:
                setattr(res, fld, float(data[fld]))
            except (ValueError, TypeError):
                return api_error(f"{fld} must be numeric.", 400)
    if "calibrated" in data:
        res.calibrated = bool(data["calibrated"])
    db.session.commit()
    return api_ok(res.to_dict())


@oae_bp.route("/api/v1/oae/save-waveform", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def save_live_oae_waveform():
    data = json_body()
    session_id = data.get("session_id")
    s = db.session.get(ScreeningSession, int(session_id)) if session_id else None
    if not s or s.test_type != "OAE":
        return api_error("Valid OAE session_id is required.", 400)

    sm = current_app.extensions["serial_manager"]
    buffer = sm.get_buffer("OAE", limit=2000)
    if not buffer:
        return api_error("NO HARDWARE DATA AVAILABLE to save.", 400, "NO_DATA")

    vals = [float(p["sample_value"]) for p in buffer]
    sr = float(buffer[-1]["sample_rate_hz"])
    is_sim = any(bool(p.get("is_simulated")) for p in buffer)

    raw_meta = save_waveform_csv(
        session=s,
        samples=vals,
        sample_rate=sr,
        waveform_type="OAE_RAW",
        amplitude_unit=buffer[-1].get("unit", "mV"),
        processing_parameters={
            "source": "SIMULATED_DEMO" if is_sim else "STM32_SERIAL",
            "response_type": "MICROPHONE_SIGNAL",
            "packet_count": len(buffer),
        },
        is_simulated=is_sim,
    )
    metrics = compute_signal_metrics(vals, sr)
    spectrum = compute_fft_spectrum(vals, sr)

    res = s.oae_result or OAEResult(session_id=s.id)
    if not s.oae_result:
        db.session.add(res)
    res.microphone_response = metrics["rms"]
    res.noise_floor = metrics["noise_level"]
    res.snr = metrics["snr_db"]
    res.signal_quality = "SIMULATED" if is_sim else metrics["signal_quality"]
    if is_sim:
        s.is_simulated = True
    db.session.commit()

    log_audit("OAE_BUFFER_CAPTURED", "ScreeningSession", s.id, {"waveform_id": raw_meta.id, "samples": len(vals), "is_simulated": is_sim})
    return api_ok({"waveform": raw_meta.to_dict(), "metrics": metrics, "spectrum": spectrum}, 201)


@oae_bp.route("/api/v1/oae/fft", methods=["POST"])
@login_required
def compute_oae_fft():
    data = json_body()
    samples = data.get("samples", [])
    sr = float(data.get("sample_rate_hz", 8000.0))
    stim_freqs = data.get("stimulus_frequencies_hz")
    if not isinstance(samples, list) or len(samples) < 4:
        return api_error("At least 4 numeric samples required for FFT.", 400)
    try:
        nums = [float(v) for v in samples]
    except (ValueError, TypeError):
        return api_error("Invalid sample value.", 400)
    # Only emit calibrated dB SPL if a valid (non-expired) OAE CalibrationRecord exists
    cal_rec = CalibrationRecord.query.filter_by(modality="OAE").first()
    cal_ref = cal_rec.reference_spl_db if (cal_rec and cal_rec.is_valid_calibrated()) else None
    spec = compute_fft_spectrum(nums, sr, calibrated_ref_spl=cal_ref)
    if stim_freqs and isinstance(stim_freqs, list):
        spec["quality"] = assess_oae_quality(nums, sr, stimulus_frequencies_hz=stim_freqs, calibrated_ref_spl=cal_ref)
    else:
        spec["quality"] = assess_oae_quality(nums, sr, calibrated_ref_spl=cal_ref)
    return api_ok(spec)
