"""STM32 NUCLEO-F446RE hardware connection, status, validation, and explicit demo mode APIs."""

from __future__ import annotations

import json
import queue
from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, stream_with_context
from flask_login import login_required

from app.models import ROLE_ADMIN, ROLE_RESEARCHER
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit
from app.services.serial_manager import PacketValidationError, list_available_ports

hardware_bp = Blueprint("hardware", __name__)


@hardware_bp.route("/api/v1/hardware/ports", methods=["GET"])
@login_required
def get_ports():
    ports = list_available_ports()
    return api_ok({"ports": ports, "count": len(ports)})


@hardware_bp.route("/api/v1/hardware/status", methods=["GET"])
@login_required
def get_status():
    sm = current_app.extensions["serial_manager"]
    return api_ok(sm.get_status())


@hardware_bp.route("/api/v1/hardware/status/stream", methods=["GET"])
@login_required
def stream_status():
    sm = current_app.extensions["serial_manager"]
    q = sm.subscribe("STATUS")

    def event_stream():
        try:
            yield f"event: status\ndata: {json.dumps(sm.get_status())}\n\n"
            while True:
                try:
                    st = q.get(timeout=5.0)
                    yield f"event: status\ndata: {json.dumps(st)}\n\n"
                except queue.Empty:
                    yield f"event: status\ndata: {json.dumps(sm.get_status())}\n\n"
        except GeneratorExit:
            pass
        finally:
            sm.unsubscribe("STATUS", q)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@hardware_bp.route("/api/v1/hardware/connect", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def connect_hardware():
    data = json_body()
    port = str(data.get("port", "")).strip()
    baud_rate = data.get("baud_rate", current_app.config["SERIAL_DEFAULT_BAUD"])
    auto_reconnect = bool(data.get("auto_reconnect", True))

    if not port:
        return api_error("Please select a COM/serial port.", 400)
    try:
        baud_int = int(baud_rate)
    except (ValueError, TypeError):
        return api_error("Baud rate must be an integer.", 400)
    if baud_int not in current_app.config["SERIAL_ALLOWED_BAUDS"]:
        return api_error(f"Unsupported baud rate: {baud_int}", 400)

    sm = current_app.extensions["serial_manager"]
    try:
        status = sm.connect(port=port, baud_rate=baud_int, auto_reconnect=auto_reconnect)
    except (ValueError, RuntimeError) as exc:
        log_audit("HARDWARE_CONNECT_FAILED", "Hardware", port, {"baud_rate": baud_int, "error": str(exc)})
        return api_error(str(exc), 503, "SERIAL_CONNECT_FAILED")

    log_audit("HARDWARE_CONNECTED", "Hardware", port, {"baud_rate": baud_int})
    return api_ok(status)


@hardware_bp.route("/api/v1/hardware/disconnect", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def disconnect_hardware():
    sm = current_app.extensions["serial_manager"]
    if sm.get_status().get("demo_mode"):
        sm.stop_demo_simulator()
    status = sm.disconnect()
    log_audit("HARDWARE_DISCONNECTED", "Hardware", status.get("port") or "NONE")
    return api_ok(status)


@hardware_bp.route("/api/v1/hardware/ping", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def ping_hardware():
    """Send a JSON Lines ping command frame to STM32 to test communication."""
    sm = current_app.extensions["serial_manager"]
    cmd = {
        "protocol_version": "1.0",
        "command": "PING",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    try:
        sm.send_command(cmd)
    except RuntimeError as exc:
        return api_error(str(exc), 503, "HARDWARE_NOT_CONNECTED")
    log_audit("HARDWARE_PING_SENT", "Hardware", sm.get_status().get("port"))
    return api_ok({"sent": cmd})


@hardware_bp.route("/api/v1/hardware/ingest", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def ingest_packet():
    """Validate and ingest a single JSON Lines packet string (useful for hardware bridge testing)."""
    data = json_body()
    raw = data.get("packet")
    if raw is None:
        return api_error("Field 'packet' (JSON string or object) is required.", 400)
    raw_line = raw if isinstance(raw, str) else json.dumps(raw)
    source = str(data.get("source", "API_BRIDGE"))[:32]
    sm = current_app.extensions["serial_manager"]
    try:
        pkt = sm.ingest_raw_line(raw_line, source=source, enforce_bound_session=bool(data.get("enforce_bound", True)))
    except PacketValidationError as exc:
        return api_error(str(exc), 422, "PACKET_VALIDATION_FAILED")
    return api_ok(pkt, 201)


@hardware_bp.route("/api/v1/hardware/demo/start", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def start_demo():
    """Explicitly opt into software demo mode (EVERY packet is tagged SIMULATED DATA)."""
    if not current_app.config.get("ALLOW_DEMO_SIMULATOR", False):
        return api_error("Software demonstration mode is disabled.", 403)
    data = json_body()
    sm = current_app.extensions["serial_manager"]
    try:
        status = sm.start_demo_simulator(
            test_type=str(data.get("test_type", "ABR")),
            session_id=str(data.get("session_id", "DEMO-S001")),
            patient_id=str(data.get("patient_id", "DEMO-P001")),
            ear=str(data.get("ear", "LEFT")),
            sample_rate_hz=float(data.get("sample_rate_hz", 50.0)),
        )
    except (ValueError, RuntimeError) as exc:
        return api_error(str(exc), 400)
    log_audit("DEMO_SIMULATOR_STARTED", "Hardware", "SIMULATOR", data)
    return api_ok(status)


@hardware_bp.route("/api/v1/hardware/demo/stop", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN, ROLE_RESEARCHER)
def stop_demo():
    sm = current_app.extensions["serial_manager"]
    status = sm.stop_demo_simulator()
    log_audit("DEMO_SIMULATOR_STOPPED", "Hardware", "SIMULATOR")
    return api_ok(status)

