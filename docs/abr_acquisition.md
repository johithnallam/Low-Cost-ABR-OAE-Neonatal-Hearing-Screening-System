# ABR Acquisition Architecture

## Signal Pipeline

`Electrode Interface → Protected Biopotential AFE → ADC → STM32 DMA Double-Buffer → DSP → Non-Blocking TX Ring Buffer → USB Serial → Flask SerialManager → ABR Dashboard`

## Firmware Implementation (`firmware/ABR/`)

- **Raw preservation:** `raw_epoch[]` stores unmodified samples before any baseline removal or filtering; raw samples are transmitted so original recordings remain immutable.
- **Stimulus trigger synchronization:** `HAL_GPIO_EXTI_Callback` raises `g_stim_trigger_flag` (no blocking calls in ISR); main loop increments `stimulus_count`.
- **Timer + DMA:** `TIM2` TRGO triggers ADC sampling into a circular double buffer (`s_dma_buf`); half/full callbacks only set flags.
- **Processing chain (`ns_abr_process_dma_block`):**
  1. Unit conversion — emits `"uV"` **only** when measured `adc_ref_voltage_v > 0` and `afe_gain > 0`; otherwise emits `"raw"`.
  2. Mean baseline removal (`ns_dsp_remove_mean`).
  3. Configurable 2nd-order biquad high-pass / low-pass filtering (`ns_dsp_biquad_*`).
  4. Peak artifact rejection incrementing `artifact_rejected`.
  5. Stimulus-synchronized ensemble averaging in `double avg_accum[]`.
  6. First-difference noise sigma & SNR (dB) estimation.

## Host-Side Analysis & UI

- **Modes:** Raw, Filtered, Averaged, and Baseline-Corrected views with bounded 2,000-sample ring buffer.
- **Metrics (`assess_abr_quality`):** Noise level, SNR (dB), response count, averaging progress, stimulus count, artifact rejections, and acquisition validity.
- **Annotations:** Manual researcher/reviewer marking for Waves I, III, and V only. Automated physiological wave detection is intentionally disabled until clinically validated.
- **Units:** Strictly electrical (`uV` when calibrated, `raw` otherwise). Never mixed with OAE acoustic measurements.

