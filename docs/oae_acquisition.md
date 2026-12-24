# OAE Acquisition Architecture

## Signal Pipeline

`Acoustic Probe Microphone → Low-Noise Mic Preamplifier → Audio ADC → STM32 DMA → Hann Window + Radix-2 FFT → Noise-Floor Estimation → Non-Blocking TX Ring Buffer → USB Serial → Flask SerialManager → OAE Dashboard`

## Firmware Implementation (`firmware/OAE/`)

- Independent buffer and configuration profile (`ns_oae_profile_t`), completely separated from ABR.
- Applies mean removal + **Hann window** (`ns_dsp_apply_hann`) prior to in-place Cooley-Tukey radix-2 FFT (`ns_dsp_fft_radix2`).
- Reports `"mV"` only when `mic_sensitivity_mv_pa > 0` and `preamp_gain > 0`; otherwise emits `"raw"`.
- Never classifies a raw microphone signal as a confirmed cochlear emission (`MICROPHONE_SIGNAL` / `UNCALIBRATED_MIC`).

## Host-Side Analysis & UI

- Time-domain microphone waveform + Hann-windowed FFT spectrum + frequency-wise response vs noise-floor chart.
- **Calibration gating:** `/api/v1/oae/fft` outputs **`dB SPL` ONLY when a valid, non-expired `OAE` `CalibrationRecord` exists** in SQLite; otherwise outputs **`dB (rel.)`**.
- **Stimulus contamination indicator (`assess_oae_quality`):** Computes the spectral energy ratio around configured stimulus frequencies (`HIGH_STIMULUS_DOMINANCE` / `MODERATE_STIMULUS_ENERGY` / `LOW_STIMULUS_DOMINANCE`).
- **Response classification labels:** Distinctly separates `MICROPHONE_SIGNAL`, `STIMULUS_RESPONSE`, `ESTIMATED_EMISSION`, and `VALIDATED_OAE`.

