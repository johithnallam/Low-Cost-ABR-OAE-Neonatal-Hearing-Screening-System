"""Documented numerical signal-processing utilities for ABR and OAE research data.

NOTE: These routines perform standard engineering signal processing only.
They do NOT implement clinically validated diagnostic thresholds or automated
physiological wave detection (Wave I/III/V).
"""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np


def _to_array(samples: Sequence[float]) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float64)
    if arr.ndim != 1 or arr.size == 0:
        return np.array([], dtype=np.float64)
    # Replace NaN/Inf defensively by linear mask check
    return arr[np.isfinite(arr)]


def baseline_correct(samples: Sequence[float], method: str = "mean") -> list[float]:
    """Remove DC offset (mean) or linear drift from a recorded waveform."""
    arr = _to_array(samples)
    if arr.size == 0:
        return []
    if method == "linear" and arr.size > 1:
        x = np.arange(arr.size, dtype=np.float64)
        slope, intercept = np.polyfit(x, arr, 1)
        corrected = arr - (slope * x + intercept)
    else:
        corrected = arr - np.mean(arr)
    return [round(float(v), 6) for v in corrected]


def moving_average_filter(samples: Sequence[float], window_size: int = 5) -> list[float]:
    """Zero-phase-like centered moving average smoothing filter."""
    arr = _to_array(samples)
    if arr.size == 0:
        return []
    w = max(1, min(int(window_size), arr.size))
    if w == 1:
        return [round(float(v), 6) for v in arr]
    if w % 2 == 0:
        w += 1
    kernel = np.ones(w, dtype=np.float64) / w
    pad = w // 2
    padded = np.pad(arr, pad, mode="edge")
    smoothed = np.convolve(padded, kernel, mode="valid")
    return [round(float(v), 6) for v in smoothed[: arr.size]]


def windowed_sinc_bandpass(
    samples: Sequence[float],
    sample_rate_hz: float,
    low_hz: float = 30.0,
    high_hz: float = 300.0,
    num_taps: int = 31,
) -> list[float]:
    """Linear-phase Hann-windowed sinc FIR bandpass filter (zero external deps beyond NumPy).

    Falls back gracefully to mean-removed signal or low-pass if cutoffs exceed Nyquist.
    """
    arr = _to_array(samples)
    if arr.size < 8 or sample_rate_hz <= 0:
        return [round(float(v), 6) for v in arr]

    nyquist = sample_rate_hz / 2.0
    lo = max(0.0, float(low_hz))
    hi = min(float(high_hz), nyquist * 0.98)
    if hi <= lo or hi <= 0:
        return baseline_correct(arr.tolist(), method="mean")

    # Apply FFT ideal brick-wall with smooth cosine taper (reliable for short buffers)
    n = arr.size
    detrended = arr - np.mean(arr)
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    spec = np.fft.rfft(detrended)

    mask = np.zeros_like(freqs)
    in_band = (freqs >= lo) & (freqs <= hi)
    mask[in_band] = 1.0

    # Gentle transition roll-off (10% of band width)
    taper = max(1.0, (hi - lo) * 0.1)
    lo_edge = (freqs >= max(0.0, lo - taper)) & (freqs < lo)
    hi_edge = (freqs > hi) & (freqs <= min(nyquist, hi + taper))
    if np.any(lo_edge):
        mask[lo_edge] = 0.5 * (1.0 + np.cos(np.pi * (lo - freqs[lo_edge]) / taper))
    if np.any(hi_edge):
        mask[hi_edge] = 0.5 * (1.0 + np.cos(np.pi * (freqs[hi_edge] - hi) / taper))

    filtered = np.fft.irfft(spec * mask, n=n)
    return [round(float(v), 6) for v in filtered]


def ensemble_average(epochs: Sequence[Sequence[float]]) -> list[float]:
    """Compute sample-wise ensemble average across equal-length (or trimmed) sweeps."""
    valid = [_to_array(e) for e in epochs if len(e) > 0]
    if not valid:
        return []
    min_len = min(a.size for a in valid)
    stacked = np.vstack([a[:min_len] for a in valid])
    avg = np.mean(stacked, axis=0)
    return [round(float(v), 6) for v in avg]


def compute_signal_metrics(samples: Sequence[float], sample_rate_hz: float = 1000.0) -> dict:
    """Compute engineering signal quality metrics (RMS, peak-to-peak, noise estimate, SNR in dB).

    Noise floor is estimated via robust median absolute deviation (MAD) of the
    first-difference high-frequency residual (sigma_hat = MAD / (0.6745 * sqrt(2))).
    """
    arr = _to_array(samples)
    if arr.size < 2:
        return {
            "sample_count": int(arr.size),
            "sample_rate_hz": float(sample_rate_hz),
            "mean": round(float(arr[0]), 6) if arr.size == 1 else 0.0,
            "rms": 0.0,
            "peak_to_peak": 0.0,
            "noise_level": 0.0,
            "snr_db": None,
            "signal_quality": "INSUFFICIENT_DATA",
        }

    centered = arr - np.mean(arr)
    rms = float(np.sqrt(np.mean(centered ** 2)))
    ptp = float(np.max(arr) - np.min(arr))

    # High-frequency residual noise estimator
    diff = np.diff(centered)
    mad = float(np.median(np.abs(diff - np.median(diff))))
    noise_sigma = mad / (0.6745 * math.sqrt(2.0)) if mad > 0 else float(np.std(diff) / math.sqrt(2.0))

    if noise_sigma > 1e-12 and rms > 0:
        snr_db = float(20.0 * math.log10(max(rms, 1e-12) / noise_sigma))
        snr_db_out = round(snr_db, 2)
    else:
        snr_db = None
        snr_db_out = None

    # Descriptive technical signal quality label (NOT clinical diagnostic threshold)
    if arr.size < 16:
        quality = "INSUFFICIENT_DATA"
    elif snr_db is None or math.isnan(snr_db):
        quality = "UNASSESSED"
    elif snr_db >= 12.0:
        quality = "HIGH_SNR"
    elif snr_db >= 3.0:
        quality = "MODERATE_SNR"
    else:
        quality = "LOW_SNR"

    return {
        "sample_count": int(arr.size),
        "sample_rate_hz": float(sample_rate_hz),
        "mean": round(float(np.mean(arr)), 6),
        "rms": round(rms, 6),
        "peak_to_peak": round(ptp, 6),
        "noise_level": round(noise_sigma, 6),
        "snr_db": snr_db_out,
        "signal_quality": quality,
    }


def compute_fft_spectrum(
    samples: Sequence[float],
    sample_rate_hz: float,
    calibrated_ref_spl: float | None = None,
) -> dict:
    """Compute single-sided Hann-windowed FFT spectrum.

    If `calibrated_ref_spl` is None, magnitudes are returned in relative dBFS/dB
    (NOT dB SPL) to avoid misrepresenting uncalibrated microphone readings.
    """
    arr = _to_array(samples)
    if arr.size < 4 or sample_rate_hz <= 0:
        return {
            "frequencies_hz": [],
            "magnitudes": [],
            "noise_floor": [],
            "unit": "dB SPL" if calibrated_ref_spl is not None else "dB (rel.)",
            "calibrated": calibrated_ref_spl is not None,
            "peak_frequency_hz": None,
            "peak_magnitude": None,
        }

    centered = arr - np.mean(arr)
    window = np.hanning(centered.size)
    win_gain = float(np.sum(window)) / 2.0
    if win_gain <= 0:
        win_gain = 1.0

    fft_vals = np.fft.rfft(centered * window)
    freqs = np.fft.rfftfreq(centered.size, d=1.0 / sample_rate_hz)
    mag_linear = np.abs(fft_vals) / win_gain
    mag_linear = np.maximum(mag_linear, 1e-12)

    if calibrated_ref_spl is not None:
        mag_db = 20.0 * np.log10(mag_linear) + float(calibrated_ref_spl)
        unit = "dB SPL"
    else:
        max_ref = max(float(np.max(mag_linear)), 1e-9)
        mag_db = 20.0 * np.log10(mag_linear / max_ref)
        unit = "dB (rel.)"

    # Estimate local noise floor via median of neighboring frequency bins
    noise_floor = np.empty_like(mag_db)
    half_win = max(2, min(8, mag_db.size // 12))
    for i in range(mag_db.size):
        lo = max(0, i - half_win)
        hi = min(mag_db.size, i + half_win + 1)
        noise_floor[i] = np.median(mag_db[lo:hi])

    # Ignore DC bin when locating dominant peak
    peak_idx = int(np.argmax(mag_db[1:]) + 1) if mag_db.size > 1 else 0

    return {
        "frequencies_hz": [round(float(f), 2) for f in freqs],
        "magnitudes": [round(float(m), 3) for m in mag_db],
        "noise_floor": [round(float(n), 3) for n in noise_floor],
        "unit": unit,
        "calibrated": calibrated_ref_spl is not None,
        "peak_frequency_hz": round(float(freqs[peak_idx]), 2),
        "peak_magnitude": round(float(mag_db[peak_idx]), 3),
    }


def apply_processing_pipeline(
    samples: Sequence[float],
    sample_rate_hz: float,
    mode: str,
    low_hz: float = 30.0,
    high_hz: float = 300.0,
    window_size: int = 5,
) -> tuple[list[float], dict]:
    """Dispatch waveform processing while returning documented parameter provenance."""
    mode_norm = (mode or "RAW").upper()
    if mode_norm == "RAW":
        out = [round(float(v), 6) for v in _to_array(samples)]
        params = {"operation": "RAW_ORIGINAL"}
    elif mode_norm == "BASELINE_CORRECTED":
        out = baseline_correct(samples, method="linear")
        params = {"operation": "LINEAR_DETREND_BASELINE_CORRECTION"}
    elif mode_norm == "FILTERED":
        out = windowed_sinc_bandpass(samples, sample_rate_hz, low_hz=low_hz, high_hz=high_hz)
        params = {
            "operation": "FFT_BANDPASS_COSINE_TAPER",
            "low_hz": float(low_hz),
            "high_hz": float(high_hz),
            "sample_rate_hz": float(sample_rate_hz),
        }
    elif mode_norm == "AVERAGED":
        out = moving_average_filter(samples, window_size=window_size)
        params = {"operation": "CENTERED_MOVING_AVERAGE", "window_size": int(window_size)}
    else:
        raise ValueError(f"Unsupported processing mode: {mode}")
    return out, params


def assess_abr_quality(
    samples: Sequence[float],
    sample_rate_hz: float,
    avg_count: int = 0,
    artifact_rejected: int = 0,
    artifact_threshold: float | None = None,
) -> dict:
    """Research-oriented ABR signal-quality report (no clinical PASS/REFER thresholds)."""
    base = compute_signal_metrics(samples, sample_rate_hz)
    arr = _to_array(samples)
    peak_abs = float(np.max(np.abs(arr))) if arr.size > 0 else 0.0
    threshold_hits = (
        int(np.sum(np.abs(arr) > float(artifact_threshold)))
        if (artifact_threshold is not None and artifact_threshold > 0 and arr.size > 0)
        else 0
    )
    total_artifacts = max(int(artifact_rejected), threshold_hits)
    return {
        **base,
        "peak_abs": round(peak_abs, 6),
        "avg_count": int(avg_count),
        "artifact_rejected": total_artifacts,
        "acquisition_validity": (
            "INVALID_TOO_SHORT" if arr.size < 16
            else ("ARTIFACT_PRESENT" if total_artifacts > 0 else "VALID_RESEARCH_RECORD")
        ),
    }


def assess_oae_quality(
    samples: Sequence[float],
    sample_rate_hz: float,
    stimulus_frequencies_hz: Sequence[float] | None = None,
    calibrated_ref_spl: float | None = None,
) -> dict:
    """Research-oriented OAE quality report including stimulus contamination indicator."""
    base = compute_signal_metrics(samples, sample_rate_hz)
    spec = compute_fft_spectrum(samples, sample_rate_hz, calibrated_ref_spl=calibrated_ref_spl)
    freqs = np.asarray(spec["frequencies_hz"], dtype=np.float64)
    mags = np.asarray(spec["magnitudes"], dtype=np.float64)

    contamination_ratio = None
    stimulus_contamination = "NOT_ASSESSED"
    if stimulus_frequencies_hz and freqs.size > 2:
        linear_pow = np.power(10.0, mags / 10.0)
        total_pow = float(np.sum(linear_pow[1:]))  # exclude DC
        stim_mask = np.zeros_like(freqs, dtype=bool)
        for sf in stimulus_frequencies_hz:
            if sf and sf > 0:
                stim_mask |= np.abs(freqs - float(sf)) <= max(35.0, sample_rate_hz / max(freqs.size * 2, 1))
        if total_pow > 1e-18:
            contamination_ratio = round(float(np.sum(linear_pow[stim_mask]) / total_pow), 4)
            if contamination_ratio >= 0.7:
                stimulus_contamination = "HIGH_STIMULUS_DOMINANCE"
            elif contamination_ratio >= 0.35:
                stimulus_contamination = "MODERATE_STIMULUS_ENERGY"
            else:
                stimulus_contamination = "LOW_STIMULUS_DOMINANCE"

    return {
        **base,
        "peak_frequency_hz": spec["peak_frequency_hz"],
        "unit": spec["unit"],
        "calibrated": spec["calibrated"],
        "stimulus_energy_ratio": contamination_ratio,
        "stimulus_contamination": stimulus_contamination,
        "acquisition_validity": (
            "INVALID_TOO_SHORT" if base["sample_count"] < 16
            else ("UNCALIBRATED_MIC_SIGNAL" if not spec["calibrated"] else "CALIBRATED_MIC_SIGNAL")
        ),
    }

