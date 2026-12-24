"""Thread-safe STM32 NUCLEO-F446RE serial manager (Stage 2).

Supports:
- JSON Lines v1.0 sample-block packets AND backward-compatible single-sample packets.
- Compact binary framed packets (0xAA 0x55 header + length + seq + CRC-16/CCITT-FALSE).
- Separate connection_status vs acquisition_status tracking.
- Packet sequence validation (missing & out-of-order detection).
- Strictly opt-in Software Demonstration Mode permanently labeled SIMULATED DATA.
"""

from __future__ import annotations

import hashlib
import json
import math
import queue
import struct
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

import serial
from serial.tools import list_ports

VALID_TEST_TYPES = {"ABR", "OAE"}
VALID_EARS = {"LEFT", "RIGHT"}
VALID_PROTOCOL_VERSIONS = {"1.0"}
VALID_UNITS = {"uV", "mV", "V", "dB", "dB SPL", "dBFS", "raw"}
VALID_ACQ_STATES = {"IDLE", "WAITING_FOR_DATA", "ACQUIRING", "PAUSED", "STOPPED", "ERROR"}

# Binary frame constants matching firmware/Communication/binary_frame.h
FRAME_SYNC0 = 0xAA
FRAME_SYNC1 = 0x55
FRAME_VERSION = 0x01
MSG_ABR_BLOCK = 0x01
MSG_OAE_BLOCK = 0x02
MSG_STATUS = 0x03

MAX_DEDUP_IDS = 5000
MAX_SUBSCRIBER_QUEUE = 256
MAX_SAMPLES_PER_BLOCK = 512


class PacketValidationError(ValueError):
    """Raised when an incoming JSON or binary packet fails validation."""


def crc16_ccitt(data: bytes) -> int:
    """CRC-16/CCITT-FALSE matching firmware ns_crc16_ccitt()."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def encode_binary_frame(msg_type: int, seq_id: int, payload: bytes) -> bytes:
    """Encode a compact binary frame with CRC-16/CCITT-FALSE checksum."""
    header = struct.pack("<BBBBHI", FRAME_SYNC0, FRAME_SYNC1, FRAME_VERSION, msg_type, len(payload), seq_id)
    crc = crc16_ccitt(header[2:] + payload)
    return header + payload + struct.pack("<H", crc)


def decode_binary_frame(frame: bytes) -> dict[str, Any]:
    """Verify sync bytes, length, version, and CRC-16/CCITT-FALSE of a binary frame."""
    if len(frame) < 12:
        raise PacketValidationError("Binary frame too short.")
    sync0, sync1, ver, msg_type, plen, seq_id = struct.unpack("<BBBBHI", frame[:10])
    if sync0 != FRAME_SYNC0 or sync1 != FRAME_SYNC1:
        raise PacketValidationError("Invalid binary frame sync bytes.")
    if ver != FRAME_VERSION:
        raise PacketValidationError(f"Unsupported binary frame version: {ver}")
    if len(frame) != 10 + plen + 2:
        raise PacketValidationError(f"Binary frame length mismatch: expected {10 + plen + 2}, got {len(frame)}")
    payload = frame[10 : 10 + plen]
    (rx_crc,) = struct.unpack("<H", frame[10 + plen :])
    calc_crc = crc16_ccitt(frame[2 : 10 + plen])
    if rx_crc != calc_crc:
        raise PacketValidationError(f"Binary frame CRC mismatch (rx=0x{rx_crc:04X}, calc=0x{calc_crc:04X}).")
    return {
        "version": ver,
        "msg_type": msg_type,
        "sequence_id": seq_id,
        "payload": payload,
        "crc_valid": True,
    }


def validate_packet(
    raw_line: str | bytes,
    max_packet_bytes: int = 4096,
    expected_test_type: str | None = None,
    expected_session_id: str | None = None,
    expected_patient_id: str | None = None,
) -> dict[str, Any]:
    """Validate a JSON Lines v1.0 packet (single sample OR sample block)."""
    if isinstance(raw_line, bytes):
        if len(raw_line) > max_packet_bytes:
            raise PacketValidationError(f"Oversized packet ({len(raw_line)} > {max_packet_bytes} bytes).")
        try:
            text = raw_line.decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise PacketValidationError("Invalid UTF-8 byte sequence.") from exc
    else:
        encoded_len = len(raw_line.encode("utf-8"))
        if encoded_len > max_packet_bytes:
            raise PacketValidationError(f"Oversized packet ({encoded_len} > {max_packet_bytes} bytes).")
        text = raw_line.strip()

    if not text:
        raise PacketValidationError("Empty packet.")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PacketValidationError(f"Malformed JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise PacketValidationError("Packet root must be a JSON object.")

    version = str(payload.get("protocol_version", "")).strip()
    if version not in VALID_PROTOCOL_VERSIONS:
        raise PacketValidationError(f"Unsupported protocol_version: {version!r}")

    device = str(payload.get("device", "")).strip()
    if not device:
        raise PacketValidationError("Missing required field: device")

    msg_id = payload.get("message_id")
    if isinstance(msg_id, bool) or not isinstance(msg_id, int) or msg_id < 0:
        raise PacketValidationError("Invalid message_id (must be non-negative integer).")

    test_type = str(payload.get("test_type", "")).strip().upper()
    if test_type not in VALID_TEST_TYPES:
        raise PacketValidationError(f"Unknown test_type: {test_type!r}")
    if expected_test_type and test_type != expected_test_type.upper():
        raise PacketValidationError(f"Test type mismatch: expected {expected_test_type}, got {test_type}")

    session_id = str(payload.get("session_id", "")).strip()
    patient_id = str(payload.get("patient_id", "")).strip()
    if not session_id or not patient_id:
        raise PacketValidationError("Missing required patient_id or session_id.")
    if expected_session_id and session_id != expected_session_id:
        raise PacketValidationError(f"Unexpected session_id: expected {expected_session_id}, got {session_id}")
    if expected_patient_id and patient_id != expected_patient_id:
        raise PacketValidationError(f"Unexpected patient_id: expected {expected_patient_id}, got {patient_id}")

    ear = str(payload.get("ear", "")).strip().upper()
    if ear not in VALID_EARS:
        raise PacketValidationError(f"Invalid ear value: {ear!r}")

    ts_raw = payload.get("timestamp")
    if ts_raw is not None and str(ts_raw).strip():
        try:
            parsed_ts = datetime.fromisoformat(str(ts_raw).strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise PacketValidationError(f"Invalid ISO timestamp: {ts_raw!r}") from exc
        ts_iso = parsed_ts.isoformat()
    elif "samples" in payload:
        # Firmware sample blocks without RTC may omit wall-clock timestamp; stamp on host receipt
        ts_iso = datetime.now(timezone.utc).isoformat()
    else:
        raise PacketValidationError("Missing required timestamp.")

    sample_rate = payload.get("sample_rate_hz")
    if (
        isinstance(sample_rate, bool)
        or not isinstance(sample_rate, (int, float))
        or not math.isfinite(sample_rate)
        or sample_rate <= 0
        or sample_rate > 250000
    ):
        raise PacketValidationError(f"Invalid sample_rate_hz: {sample_rate!r}")

    # Optional explicit unit validation
    unit_val = payload.get("amplitude_unit", payload.get("unit"))
    if unit_val is not None and str(unit_val) not in VALID_UNITS:
        raise PacketValidationError(f"Invalid unit: {unit_val!r}")

    # Optional checksum verification on JSON sample array
    if "checksum_crc16" in payload and "samples" in payload and isinstance(payload["samples"], list):
        canonical = json.dumps(payload["samples"], separators=(",", ":")).encode("utf-8")
        expected_crc = crc16_ccitt(canonical)
        rx_crc_raw = payload["checksum_crc16"]
        try:
            rx_crc = int(rx_crc_raw, 16) if isinstance(rx_crc_raw, str) else int(rx_crc_raw)
        except (ValueError, TypeError) as exc:
            raise PacketValidationError("Invalid checksum_crc16 format.") from exc
        if rx_crc != expected_crc:
            raise PacketValidationError(
                f"Sample-block CRC16 mismatch (rx=0x{rx_crc:04X}, calc=0x{expected_crc:04X})."
            )

    # Extract sample list (sample-block OR backward-compatible scalar)
    samples_list: list[float] = []
    unit = str(unit_val) if unit_val is not None else ("uV" if test_type == "ABR" else "mV")

    if "samples" in payload:
        raw_samples = payload["samples"]
        if not isinstance(raw_samples, list) or len(raw_samples) == 0:
            raise PacketValidationError("Field 'samples' must be a non-empty array.")
        if len(raw_samples) > MAX_SAMPLES_PER_BLOCK:
            raise PacketValidationError(f"Too many samples in block ({len(raw_samples)} > {MAX_SAMPLES_PER_BLOCK}).")
        declared_count = payload.get("sample_count")
        if declared_count is not None and int(declared_count) != len(raw_samples):
            raise PacketValidationError(
                f"sample_count mismatch: declared {declared_count}, got {len(raw_samples)}."
            )
        for v in raw_samples:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise PacketValidationError(f"Non-numeric sample in block: {v!r}")
            samples_list.append(float(v))
    elif test_type == "ABR":
        if "amplitude_uv" not in payload:
            raise PacketValidationError("ABR packet missing numeric field 'amplitude_uv' or 'samples'.")
        val = payload["amplitude_uv"]
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise PacketValidationError(f"Non-numeric amplitude_uv: {val!r}")
        if unit_val is not None and str(unit_val) not in ("uV", "mV", "V", "raw"):
            raise PacketValidationError(f"Invalid ABR amplitude unit: {unit_val!r}")
        samples_list = [float(val)]
        unit = str(unit_val) if unit_val else "uV"
    else:
        raw_val = payload.get("microphone_response", payload.get("amplitude_mv", payload.get("amplitude_uv")))
        if raw_val is None:
            raise PacketValidationError("OAE packet missing 'microphone_response', 'amplitude_mv', or 'samples'.")
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)) or not math.isfinite(raw_val):
            raise PacketValidationError(f"Non-numeric OAE sample: {raw_val!r}")
        samples_list = [float(raw_val)]
        if unit_val is None:
            unit = "uV" if ("amplitude_uv" in payload and "amplitude_mv" not in payload and "microphone_response" not in payload) else "mV"

    if test_type == "ABR" and unit not in ("uV", "mV", "V", "raw"):
        raise PacketValidationError(f"Invalid ABR unit: {unit!r}")

    def _opt_float(key: str) -> float | None:
        val = payload.get(key)
        if val is None:
            return None
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise PacketValidationError(f"Non-numeric field '{key}'.")
        return float(val)

    def _opt_int(key: str) -> int:
        val = payload.get(key, 0)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise PacketValidationError(f"Invalid non-negative integer field '{key}'.")
        return int(val)

    acq_status = str(payload.get("acquisition_status", "ACQUIRING")).upper()
    if acq_status not in VALID_ACQ_STATES:
        acq_status = "ACQUIRING"

    first_val = samples_list[0]
    normalized = {
        "protocol_version": version,
        "device": device[:64],
        "message_id": msg_id,
        "test_type": test_type,
        "session_id": session_id[:40],
        "patient_id": patient_id[:32],
        "ear": ear,
        "timestamp": ts_iso,
        "sample_rate_hz": float(sample_rate),
        "sample_count": len(samples_list),
        "samples": samples_list,
        "sample_value": first_val,
        "amplitude_uv": first_val if test_type == "ABR" else None,
        "microphone_response": first_val if test_type == "OAE" else None,
        "unit": unit,
        "amplitude_unit": unit,
        "acquisition_status": acq_status,
        "frequency_hz": _opt_float("frequency_hz"),
        "noise_floor": _opt_float("noise_floor") if "noise_floor" in payload else _opt_float("noise_estimate"),
        "snr": _opt_float("snr") if "snr" in payload else _opt_float("snr_db"),
        "stimulus_count": _opt_int("stimulus_count"),
        "avg_count": _opt_int("avg_count"),
        "artifact_rejected": _opt_int("artifact_rejected"),
        "signal_quality": str(payload.get("signal_quality", "VALID"))[:32],
        "is_simulated": False,
        "source": "STM32_SERIAL",
    }
    return normalized


def list_available_ports() -> list[dict[str, str]]:
    """Detect available USB/serial COM ports via PySerial."""
    ports = [
        {
            "device": p.device,
            "description": p.description or "Serial Device",
            "hwid": p.hwid or "",
            "manufacturer": p.manufacturer or "",
        }
        for p in list_ports.comports()
    ]
    ports.sort(key=lambda item: item["device"])
    return ports


class SerialManager:
    """Thread-safe STM32 serial link with separate connection & acquisition state."""

    def __init__(
        self,
        default_baud: int = 115200,
        read_timeout: float = 1.0,
        max_packet_bytes: int = 4096,
        reconnect_interval: float = 3.0,
        buffer_maxlen: int = 2000,
    ) -> None:
        self._lock = threading.RLock()
        self.default_baud = default_baud
        self.read_timeout = read_timeout
        self.max_packet_bytes = max_packet_bytes
        self.reconnect_interval = reconnect_interval
        self.buffer_maxlen = buffer_maxlen

        self._serial: serial.Serial | None = None
        self._reader_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._auto_reconnect = True

        self._port: str | None = None
        self._baud_rate: int = default_baud
        self._connection_status: str = "DISCONNECTED"   # DISCONNECTED | CONNECTED | ERROR
        self._acquisition_status: str = "IDLE"          # IDLE | WAITING_FOR_DATA | ACQUIRING | PAUSED | STOPPED | ERROR
        self._device_id: str = "NONE"
        self._last_error: str | None = None

        self._packet_count: int = 0
        self._sample_total: int = 0
        self._error_count: int = 0
        self._duplicate_count: int = 0
        self._missing_packet_count: int = 0
        self._out_of_order_count: int = 0
        self._last_received_at: str | None = None
        self._last_packet: dict[str, Any] | None = None

        # Separate pipeline counters (never mix ABR & OAE)
        self._pipeline_stats: dict[str, dict[str, Any]] = {
            "ABR": {"stimulus_count": 0, "avg_count": 0, "artifact_rejected": 0, "noise_estimate": None, "snr_db": None},
            "OAE": {"stimulus_count": 0, "noise_estimate": None, "snr_db": None},
        }

        self._bound_session: dict[str, str] | None = None
        self._seen_msg_ids: deque[tuple[str, int]] = deque(maxlen=MAX_DEDUP_IDS)
        self._seen_msg_set: set[tuple[str, int]] = set()
        self._last_seq_by_session: dict[str, int] = {}

        self._buffers: dict[str, deque[dict[str, Any]]] = {
            "ABR": deque(maxlen=buffer_maxlen),
            "OAE": deque(maxlen=buffer_maxlen),
        }
        self._subscribers: dict[str, list[queue.Queue]] = {"ABR": [], "OAE": [], "STATUS": []}

        # Explicit opt-in software demo simulator
        self._demo_thread: threading.Thread | None = None
        self._demo_stop = threading.Event()
        self._demo_active = False
        self._demo_config: dict[str, Any] | None = None

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            combined_status = (
                "ACQUIRING" if self._acquisition_status == "ACQUIRING" and not self._demo_active
                else self._connection_status
            )
            return {
                "status": combined_status,
                "connection_status": self._connection_status,
                "acquisition_status": self._acquisition_status,
                "connected": self._serial is not None and self._serial.is_open,
                "port": self._port,
                "baud_rate": self._baud_rate,
                "device_id": self._device_id,
                "packet_count": self._packet_count,
                "sample_total": self._sample_total,
                "error_count": self._error_count,
                "duplicate_count": self._duplicate_count,
                "missing_packet_count": self._missing_packet_count,
                "out_of_order_count": self._out_of_order_count,
                "last_received_at": self._last_received_at,
                "last_packet": self._last_packet,
                "last_error": self._last_error,
                "auto_reconnect": self._auto_reconnect,
                "bound_session": self._bound_session,
                "abr_buffer_count": len(self._buffers["ABR"]),
                "oae_buffer_count": len(self._buffers["OAE"]),
                "abr_stats": dict(self._pipeline_stats["ABR"]),
                "oae_stats": dict(self._pipeline_stats["OAE"]),
                "demo_mode": self._demo_active,
                "demo_config": self._demo_config,
            }

    def get_buffer(self, test_type: str, limit: int = 500) -> list[dict[str, Any]]:
        tt = test_type.upper()
        if tt not in VALID_TEST_TYPES:
            return []
        with self._lock:
            items = list(self._buffers[tt])
        return items[-max(1, min(limit, self.buffer_maxlen)) :]

    def clear_buffer(self, test_type: str | None = None) -> None:
        with self._lock:
            if test_type and test_type.upper() in VALID_TEST_TYPES:
                self._buffers[test_type.upper()].clear()
            else:
                self._buffers["ABR"].clear()
                self._buffers["OAE"].clear()
            self._seen_msg_ids.clear()
            self._seen_msg_set.clear()
            self._last_seq_by_session.clear()

    def bind_session(self, test_type: str, session_code: str, patient_code: str, ear: str) -> None:
        with self._lock:
            self._bound_session = {
                "test_type": test_type.upper(),
                "session_id": session_code,
                "patient_id": patient_code,
                "ear": ear.upper(),
            }
            self._acquisition_status = "WAITING_FOR_DATA"
            self._broadcast_status()

    def unbind_session(self) -> None:
        with self._lock:
            self._bound_session = None
            self._acquisition_status = "IDLE"
            self._broadcast_status()

    def update_config(
        self,
        baud_rate: int | None = None,
        read_timeout: float | None = None,
        auto_reconnect: bool | None = None,
    ) -> None:
        with self._lock:
            if baud_rate is not None:
                self._baud_rate = int(baud_rate)
            if read_timeout is not None:
                self.read_timeout = max(0.1, min(float(read_timeout), 10.0))
            if auto_reconnect is not None:
                self._auto_reconnect = bool(auto_reconnect)

    def subscribe(self, channel: str) -> queue.Queue:
        ch = channel.upper()
        if ch not in self._subscribers:
            ch = "STATUS"
        q: queue.Queue = queue.Queue(maxsize=MAX_SUBSCRIBER_QUEUE)
        with self._lock:
            self._subscribers[ch].append(q)
        return q

    def unsubscribe(self, channel: str, q: queue.Queue) -> None:
        ch = channel.upper()
        with self._lock:
            subs = self._subscribers.get(ch, [])
            if q in subs:
                subs.remove(q)

    def _publish(self, channel: str, data: dict[str, Any]) -> None:
        for q in list(self._subscribers.get(channel, [])):
            try:
                q.put_nowait(data)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(data)
                except (queue.Empty, queue.Full):
                    pass

    def _broadcast_status(self) -> None:
        self._publish("STATUS", self.get_status())

    def connect(self, port: str, baud_rate: int | None = None, auto_reconnect: bool = True) -> dict[str, Any]:
        if not port or not str(port).strip():
            raise ValueError("Serial port must be specified.")
        baud = int(baud_rate or self.default_baud)
        if baud <= 0:
            raise ValueError("Baud rate must be positive.")

        with self._lock:
            if self._demo_active:
                self.stop_demo_simulator()
            self._disconnect_locked(clear_port=False)
            self._port = str(port).strip()
            self._baud_rate = baud
            self._auto_reconnect = bool(auto_reconnect)
            self._last_error = None
            try:
                ser = serial.Serial(
                    port=self._port,
                    baudrate=self._baud_rate,
                    timeout=self.read_timeout,
                    write_timeout=self.read_timeout,
                )
            except (serial.SerialException, OSError) as exc:
                self._connection_status = "ERROR"
                self._acquisition_status = "ERROR"
                self._last_error = f"Unable to open {self._port}: {exc}"
                self._error_count += 1
                self._broadcast_status()
                raise RuntimeError(self._last_error) from exc

            self._serial = ser
            self._connection_status = "CONNECTED"
            self._acquisition_status = "WAITING_FOR_DATA"
            self._device_id = f"SERIAL:{self._port}"
            self._stop_event.clear()
            self._reader_thread = threading.Thread(target=self._reader_loop, name="neuroscan-serial-reader", daemon=True)
            self._reader_thread.start()
            self._broadcast_status()
            return self.get_status()

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            self._disconnect_locked(clear_port=False)
            self._connection_status = "DISCONNECTED"
            self._acquisition_status = "IDLE"
            self._last_error = None
            self._broadcast_status()
            return self.get_status()

    def _disconnect_locked(self, clear_port: bool = False) -> None:
        self._stop_event.set()
        ser = self._serial
        self._serial = None
        if ser is not None:
            try:
                if ser.is_open:
                    ser.close()
            except Exception:
                pass
        thread = self._reader_thread
        self._reader_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        if clear_port:
            self._port = None

    def send_command(self, command: dict[str, Any]) -> bool:
        line = (json.dumps(command) + "\n").encode("utf-8")
        with self._lock:
            if self._serial is None or not self._serial.is_open:
                raise RuntimeError("No STM32 serial connection is active.")
            try:
                self._serial.write(line)
                self._serial.flush()
                return True
            except (serial.SerialException, OSError) as exc:
                self._error_count += 1
                self._last_error = f"Serial write failed: {exc}"
                self._connection_status = "ERROR"
                self._broadcast_status()
                raise RuntimeError(self._last_error) from exc

    def _reader_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                ser = self._serial
                port = self._port
                baud = self._baud_rate
                reconnect = self._auto_reconnect

            if ser is None or not ser.is_open:
                if not reconnect or not port or self._stop_event.is_set():
                    break
                time.sleep(self.reconnect_interval)
                if self._stop_event.is_set():
                    break
                try:
                    new_ser = serial.Serial(
                        port=port, baudrate=baud, timeout=self.read_timeout, write_timeout=self.read_timeout
                    )
                    with self._lock:
                        if self._stop_event.is_set():
                            new_ser.close()
                            break
                        self._serial = new_ser
                        self._connection_status = "CONNECTED"
                        self._acquisition_status = "WAITING_FOR_DATA"
                        self._last_error = None
                        self._broadcast_status()
                except (serial.SerialException, OSError) as exc:
                    with self._lock:
                        self._connection_status = "ERROR"
                        self._error_count += 1
                        self._last_error = f"Reconnect failed on {port}: {exc}"
                        self._broadcast_status()
                continue

            try:
                raw_line = ser.readline(self.max_packet_bytes + 64)
            except (serial.SerialException, OSError) as exc:
                with self._lock:
                    self._error_count += 1
                    self._last_error = f"USB/serial read error: {exc}"
                    self._connection_status = "ERROR"
                    self._acquisition_status = "ERROR"
                    try:
                        ser.close()
                    except Exception:
                        pass
                    self._serial = None
                    self._broadcast_status()
                continue

            if not raw_line:
                continue
            if not raw_line.endswith(b"\n") and len(raw_line) <= self.max_packet_bytes:
                with self._lock:
                    self._error_count += 1
                    self._last_error = "Incomplete packet received (missing newline terminator)."
                continue
            try:
                self.ingest_raw_line(raw_line, source="STM32_SERIAL")
            except PacketValidationError as exc:
                with self._lock:
                    self._error_count += 1
                    self._last_error = str(exc)
                    self._broadcast_status()

    def ingest_raw_line(
        self,
        raw_line: str | bytes,
        source: str = "STM32_SERIAL",
        enforce_bound_session: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            bound = dict(self._bound_session) if (enforce_bound_session and self._bound_session) else None
        packet = validate_packet(
            raw_line,
            max_packet_bytes=self.max_packet_bytes,
            expected_test_type=bound["test_type"] if bound else None,
            expected_session_id=bound["session_id"] if bound else None,
            expected_patient_id=bound["patient_id"] if bound else None,
        )
        packet["source"] = source
        packet["is_simulated"] = source != "STM32_SERIAL"
        return self.ingest_validated_packet(packet)

    def ingest_validated_packet(self, packet: dict[str, Any]) -> dict[str, Any]:
        sid = packet["session_id"]
        msg_id = int(packet["message_id"])
        dedup_key = (sid, msg_id)

        with self._lock:
            if dedup_key in self._seen_msg_set:
                self._duplicate_count += 1
                return packet

            # Sequence validation (missing / out-of-order packets)
            prev_seq = self._last_seq_by_session.get(sid)
            if prev_seq is not None:
                if msg_id > prev_seq + 1:
                    self._missing_packet_count += msg_id - prev_seq - 1
                elif msg_id < prev_seq:
                    self._out_of_order_count += 1
            if prev_seq is None or msg_id > prev_seq:
                self._last_seq_by_session[sid] = msg_id

            if len(self._seen_msg_ids) == self._seen_msg_ids.maxlen:
                self._seen_msg_set.discard(self._seen_msg_ids.popleft())
            self._seen_msg_ids.append(dedup_key)
            self._seen_msg_set.add(dedup_key)

            tt = packet["test_type"]
            samples = packet.get("samples") or [packet["sample_value"]]
            # Store individual sample entries in ring buffer so charts update smoothly
            for idx, sval in enumerate(samples):
                entry = dict(packet)
                entry["sample_value"] = float(sval)
                entry["block_index"] = idx
                self._buffers[tt].append(entry)

            self._packet_count += 1
            self._sample_total += len(samples)
            self._device_id = packet.get("device", self._device_id)
            self._last_received_at = datetime.now(timezone.utc).isoformat()
            self._last_packet = packet
            if not packet.get("is_simulated"):
                self._acquisition_status = "ACQUIRING"

            pstat = self._pipeline_stats[tt]
            pstat["stimulus_count"] = max(pstat["stimulus_count"], int(packet.get("stimulus_count", 0)))
            if tt == "ABR":
                pstat["avg_count"] = max(pstat["avg_count"], int(packet.get("avg_count", 0)))
                pstat["artifact_rejected"] = max(pstat["artifact_rejected"], int(packet.get("artifact_rejected", 0)))
            if packet.get("noise_floor") is not None:
                pstat["noise_estimate"] = packet["noise_floor"]
            if packet.get("snr") is not None:
                pstat["snr_db"] = packet["snr"]

        # Publish each sample entry cleanly to SSE subscribers
        for sval in samples:
            ev = dict(packet)
            ev["sample_value"] = float(sval)
            self._publish(tt, ev)
        return packet

    # ------------------------------------------------------------------
    # Explicit Software Demonstration Mode (ALWAYS labeled SIMULATED DATA)
    # ------------------------------------------------------------------
    def start_demo_simulator(
        self,
        test_type: str = "ABR",
        session_id: str = "DEMO-S001",
        patient_id: str = "DEMO-P001",
        ear: str = "LEFT",
        sample_rate_hz: float = 100.0,
    ) -> dict[str, Any]:
        tt = test_type.upper()
        if tt not in VALID_TEST_TYPES:
            raise ValueError("Demo test_type must be ABR or OAE.")
        ear_clean = ear.upper()
        if ear_clean not in VALID_EARS:
            raise ValueError("Demo ear must be LEFT or RIGHT.")

        with self._lock:
            if self._serial is not None and self._serial.is_open:
                raise RuntimeError("Disconnect physical STM32 hardware before starting demo mode.")
            self.stop_demo_simulator()
            self._demo_stop.clear()
            self._demo_active = True
            self._acquisition_status = "ACQUIRING"
            self._demo_config = {
                "test_type": tt,
                "session_id": session_id,
                "patient_id": patient_id,
                "ear": ear_clean,
                "sample_rate_hz": float(sample_rate_hz),
            }
            self._demo_thread = threading.Thread(
                target=self._demo_loop,
                args=(dict(self._demo_config),),
                name="neuroscan-demo-simulator",
                daemon=True,
            )
            self._demo_thread.start()
            self._broadcast_status()
            return self.get_status()

    def stop_demo_simulator(self) -> dict[str, Any]:
        self._demo_stop.set()
        with self._lock:
            thread = self._demo_thread
            self._demo_thread = None
            self._demo_active = False
            self._demo_config = None
            if self._connection_status != "CONNECTED":
                self._acquisition_status = "IDLE"
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._broadcast_status()
        return self.get_status()

    def _demo_loop(self, cfg: dict[str, Any]) -> None:
        """Emit clearly tagged SIMULATED sample-block packets for software verification."""
        msg_id = 1
        t = 0.0
        rate = max(20.0, min(float(cfg["sample_rate_hz"]), 400.0))
        dt = 1.0 / rate
        tt = cfg["test_type"]
        block_size = 4 if tt == "ABR" else 8

        while not self._demo_stop.is_set():
            block: list[float] = []
            for _ in range(block_size):
                if tt == "ABR":
                    phase = (t * 50.0) % 1.0
                    ms = phase * 20.0
                    val = (
                        0.35 * math.exp(-((ms - 1.6) ** 2) / 0.18)
                        + 0.45 * math.exp(-((ms - 3.8) ** 2) / 0.25)
                        + 0.85 * math.exp(-((ms - 5.8) ** 2) / 0.35)
                        - 0.25 * math.exp(-((ms - 7.1) ** 2) / 0.40)
                        + 0.08 * math.sin(2.0 * math.pi * 60.0 * t)
                    )
                else:
                    val = (
                        0.65 * math.sin(2.0 * math.pi * 1000.0 * t)
                        + 0.90 * math.sin(2.0 * math.pi * 2000.0 * t)
                        + 0.50 * math.sin(2.0 * math.pi * 3000.0 * t)
                        + 0.12 * math.sin(2.0 * math.pi * 1350.0 * t)
                    )
                block.append(round(val, 4))
                t += dt

            packet = {
                "protocol_version": "1.0",
                "device": "SIMULATED_SOFTWARE_SOURCE",
                "message_id": msg_id,
                "test_type": tt,
                "session_id": cfg["session_id"],
                "patient_id": cfg["patient_id"],
                "ear": cfg["ear"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "sample_rate_hz": rate,
                "sample_count": len(block),
                "samples": block,
                "sample_value": block[0],
                "amplitude_uv": block[0] if tt == "ABR" else None,
                "microphone_response": block[0] if tt == "OAE" else None,
                "unit": "uV" if tt == "ABR" else "mV",
                "amplitude_unit": "uV" if tt == "ABR" else "mV",
                "acquisition_status": "ACQUIRING",
                "stimulus_count": msg_id,
                "avg_count": msg_id if tt == "ABR" else 0,
                "artifact_rejected": 0,
                "noise_floor": 0.08 if tt == "ABR" else 0.12,
                "snr": None,
                "signal_quality": "SIMULATED",
                "is_simulated": True,
                "source": "SIMULATED_DEMO",
            }
            self.ingest_validated_packet(packet)
            msg_id += 1
            time.sleep(max(0.04, dt * block_size))

    def shutdown(self) -> None:
        self.stop_demo_simulator()
        with self._lock:
            self._disconnect_locked(clear_port=True)
            self._connection_status = "DISCONNECTED"
            self._acquisition_status = "IDLE"


serial_manager = SerialManager()
