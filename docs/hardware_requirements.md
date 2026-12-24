# Hardware Requirements & Current Workspace Audit

## 1. Current Workspace Audit (Stage 2 Entry State)

| Question | Finding in Workspace |
|---|---|
| Existing STM32 firmware | **None prior to Stage 2.** Added STM32CubeIDE-compatible C/HAL source skeleton in `firmware/`. |
| Physical ABR acquisition hardware | **Not present / not attached** in this environment. |
| Physical OAE acquisition hardware | **Not present / not attached** in this environment. |
| Analog front-end (AFE) components | **Not populated / unspecified.** |
| External ADC | **Not populated / unspecified.** |
| Verified sampling rates | **None measured on hardware.** Software/firmware supports configurable rates (`1–250,000 Hz`). |
| Stimulus-generation hardware | **Not present / unspecified.** |
| USB communication implemented | Host-side PySerial bridge + firmware ST-Link VCP (`USART2`, `115200 8N1`) JSON Lines v1.0 & CRC-16 binary framing spec. |

> **Critical Engineering Note:** An **STM32 NUCLEO-F446RE board alone CANNOT acquire clinically or scientifically valid neonatal ABR or OAE signals.** Its internal 12-bit ADC lacks microvolt-scale low-noise gain, medical-grade CMRR, patient electrical isolation, acoustic stimulus drivers, and probe-microphone low-noise amplification.

## 2. Required Hardware Signal Paths

### ABR Signal Path (Proposed / Still Required)
1. Surface EEG/ABR electrodes (vertex/high forehead, ipsilateral mastoid, ground/DRL).
2. Input protection (ESD/defib clamping, series current limiting) & patient isolation (IEC 60601-1 compliance before any human contact).
3. Low-noise biopotential Analog Front-End (e.g., high-CMRR instrumentation amp + programmable gain + analog anti-aliasing bandpass filter).
4. High-resolution external ADC (16-bit or 24-bit recommended, SPI/I2S) OR validated amplified input into STM32 ADC.
5. Synchronized acoustic click/tone-burst stimulus generator with hardware trigger routed to STM32 EXTI pin.

### OAE Signal Path (Proposed / Still Required)
1. Neonatal acoustic OAE probe containing miniature low-noise microphone + speaker transducer(s) (1 for TEOAE, 2 for DPOAE).
2. Low-noise microphone preamplifier with anti-aliasing filter.
3. Audio ADC (16-bit or 24-bit, `>= 8 kHz` to `48 kHz` sampling recommended via I2S/SPI).
4. Calibrated DAC/speaker driver for acoustic stimulation.
5. Acoustic calibration coupler (2 cc / ear simulator) & reference sound-level meter for SPL calibration.

## 3. Recommended Development Stages

1. **Bench Simulation (Current State):** Validate Flask UI, SQLite DB, serial parser, FFT, calibration gating, and PDF reports using explicit `SIMULATED` mode.
2. **STM32 Loopback / Function Generator Test:** Flash `firmware/` onto NUCLEO-F446RE and inject known millivolt/microvolt-equivalent signals via attenuated function generator to verify DMA timing, CRC-16, and SNR.
3. **Custom AFE & Acoustic Probe Integration:** Populate protected biopotential AFE (ABR) and probe preamp + audio ADC (OAE), measure actual Vref, gain, offset, and acoustic coupler sensitivity, and record them via `/api/v1/calibration`.
4. **Phantom / Artificial Ear Validation:** Validate end-to-end frequency response and noise floor before any IRB-approved human research protocol.

