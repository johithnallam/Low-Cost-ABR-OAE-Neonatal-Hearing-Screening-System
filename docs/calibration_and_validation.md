# Calibration and Validation Framework

## Core Integrity Policy

- **No invented defaults:** `CalibrationRecord` rows start as **`NOT_CALIBRATED`** with all measurement fields `NULL`.
- **Valid states:** `NOT_CALIBRATED`, `CALIBRATION_REQUIRED`, `CALIBRATED`, `CALIBRATION_EXPIRED`.
- **Automatic expiration:** Records past `expires_at` automatically evaluate to `CALIBRATION_EXPIRED`.
- **Strict unit gating:** Physical calibrated units (`dB SPL` / calibrated `uV`) are **disabled** unless a valid, non-expired `CALIBRATED` record exists with a documented `instrument_id`.

## Required Measurements per Modality

### ABR Calibration (`/api/v1/calibration/ABR`)
- `adc_ref_voltage_v` — Measured Vref using a calibrated multimeter.
- `adc_resolution_bits` — Actual ADC resolution (e.g., 12, 16, or 24 bits).
- `afe_gain` — Measured end-to-end AFE gain using attenuated precision sine/pulse source.
- `offset_correction` — Measured DC input-referred offset.
- `verified_sample_rate_hz` — Measured timer trigger frequency using oscilloscope/logic analyzer.
- `timing_error_pct` — Percentage deviation from nominal sampling rate.
- `instrument_id` — Serial/ID of reference test instrument (required before setting `CALIBRATED`).

### OAE Calibration (`/api/v1/calibration/OAE`)
- `mic_sensitivity_mv_pa` — Measured probe microphone sensitivity in mV/Pa.
- `reference_spl_db` — Reference coupler SPL (e.g., measured with a 94 dB SPL acoustic calibrator).
- `frequency_response_notes` — Swept response flatness notes across 500–8000 Hz.
- `verified_sample_rate_hz` — Verified audio ADC sample clock.
- `instrument_id` — Acoustic calibrator / coupler identifier.

## Electrical Test-Signal Verification Checklist
1. Inject known amplitude sine/square test signal through the AFE input divider.
2. Verify peak-to-peak readout matches expected gain within tolerance.
3. Verify FFT peak bin matches injected frequency within ±1 bin width.
4. Confirm zero stimulus-trigger drift across 1,000 sweeps.
5. Record all instrument serial numbers and expiration dates in `/api/v1/calibration`.

