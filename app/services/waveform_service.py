"""Waveform persistence service (CSV files outside SQLite with SHA-256 integrity).

Raw recordings are immutable — derived/processed waveforms are always saved as
separate files in storage/processed/ referencing parent_waveform_id.
"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from flask import current_app

from app.extensions import db
from app.models import ScreeningSession, WaveformMetadata


def _safe_filename(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in name)


def _resolve_safe_path(relative_or_abs: str) -> Path:
    base_dir = Path(current_app.config["STORAGE_DIR"]).resolve()
    candidate = Path(relative_or_abs)
    if not candidate.is_absolute():
        candidate = (base_dir / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if base_dir not in candidate.parents and candidate != base_dir:
        raise ValueError("Resolved waveform path escapes storage directory.")
    return candidate


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def save_waveform_csv(
    session: ScreeningSession,
    samples: Sequence[float],
    sample_rate: float,
    waveform_type: str = "RAW",
    amplitude_unit: str = "uV",
    processing_parameters: dict | None = None,
    parent_waveform_id: int | None = None,
    is_simulated: bool = False,
    time_axis: Sequence[float] | None = None,
) -> WaveformMetadata:
    """Write a waveform to CSV inside storage/waveforms (or processed/) and log metadata."""
    wf_type = waveform_type.upper().strip()
    is_raw = wf_type in ("RAW", "OAE_RAW")

    storage_root = Path(current_app.config["STORAGE_DIR"]).resolve()
    target_dir = Path(
        current_app.config["WAVEFORM_DIR"] if is_raw else current_app.config["PROCESSED_DIR"]
    ).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%f")
    fname = _safe_filename(
        f"{session.session_code}_{session.test_type}_{wf_type}_{ts_tag}.csv"
    )
    full_path = target_dir / fname

    # Never overwrite an existing raw recording
    if full_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing waveform file: {fname}")

    unit_clean = (amplitude_unit or ("uV" if session.test_type == "ABR" else "mV")).strip()[:20]
    time_unit = "ms" if session.test_type == "ABR" else "ms"
    dt_ms = 1000.0 / float(sample_rate) if sample_rate and sample_rate > 0 else 1.0

    with full_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["index", f"time_{time_unit}", f"amplitude_{unit_clean}"])
        for idx, val in enumerate(samples):
            t_val = float(time_axis[idx]) if (time_axis is not None and idx < len(time_axis)) else idx * dt_ms
            writer.writerow([idx, f"{t_val:.4f}", f"{float(val):.6f}"])

    checksum = _sha256_file(full_path)
    rel_path = full_path.relative_to(storage_root).as_posix()

    meta = WaveformMetadata(
        session_id=session.id,
        parent_waveform_id=parent_waveform_id,
        waveform_type=wf_type,
        file_path=rel_path,
        sample_rate=float(sample_rate),
        sample_count=len(samples),
        amplitude_unit=unit_clean,
        checksum=checksum,
        processing_parameters=json.dumps(processing_parameters or {"operation": wf_type}),
        is_simulated=bool(is_simulated or session.is_simulated),
    )
    db.session.add(meta)
    db.session.commit()
    return meta


def load_waveform_csv(meta: WaveformMetadata) -> dict:
    """Read waveform samples and verify SHA-256 checksum integrity."""
    full_path = _resolve_safe_path(meta.file_path)
    if not full_path.exists():
        raise FileNotFoundError(f"Waveform file missing: {meta.file_path}")

    actual_checksum = _sha256_file(full_path)
    checksum_valid = actual_checksum == meta.checksum

    indices: list[int] = []
    times: list[float] = []
    values: list[float] = []

    with full_path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        for row in reader:
            if len(row) < 3:
                continue
            try:
                indices.append(int(row[0]))
                times.append(float(row[1]))
                values.append(float(row[2]))
            except ValueError:
                continue

    return {
        "metadata": meta.to_dict(),
        "header": header or [],
        "checksum_valid": checksum_valid,
        "indices": indices,
        "times_ms": times,
        "samples": values,
    }


def waveform_csv_content(meta: WaveformMetadata) -> str:
    full_path = _resolve_safe_path(meta.file_path)
    if not full_path.exists():
        raise FileNotFoundError(f"Waveform file missing: {meta.file_path}")
    return full_path.read_text(encoding="utf-8")

