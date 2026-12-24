# NEUROSCAN — Low-Cost ABR/OAE Neonatal Hearing Screening System

**Advanced Neonatal Hearing Research & Monitoring Platform**  
*A full-stack, offline-first biomedical research dashboard and STM32 NUCLEO-F446RE hardware-integration architecture for experimental Auditory Brainstem Response (ABR) and Otoacoustic Emissions (OAE) monitoring.*

![Python](https://img.shields.io/badge/Python-3.11%2B-2563EB?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-101C32?style=flat-square&logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy-06B6D4?style=flat-square&logo=sqlite&logoColor=white)
![STM32](https://img.shields.io/badge/Hardware-STM32%20NUCLEO--F446RE-03234B?style=flat-square&logo=stmicroelectronics&logoColor=white)
![Tests](https://img.shields.io/badge/Pytest-32%20Passed-16A34A?style=flat-square&logo=pytest&logoColor=white)
![Mode](https://img.shields.io/badge/Runtime-100%25%20Offline-64748B?style=flat-square)

> **Experimental Academic Prototype Disclaimer:** NEUROSCAN is an experimental academic research platform, **not** a clinically validated medical diagnostic device. It must not be used independently for medical diagnosis, clinical screening decisions, or treatment. Automated Wave I/III/V detection and clinical `PASS`/`REFER` thresholding are intentionally disabled pending calibrated clinical validation.

---

## Suggested GitHub Repository Description

> **Full-stack offline biomedical research dashboard (Flask, SQLAlchemy, Chart.js, ReportLab) & STM32 NUCLEO-F446RE C/HAL firmware architecture for low-cost ABR/OAE neonatal hearing screening.**

**Suggested Topics:** `biomedical-engineering` `stm32` `stm32f446re` `abr` `oae` `neonatal-hearing-screening` `flask` `chartjs` `signal-processing` `fft` `pyserial` `reportlab` `offline-first` `embedded-systems`

---

## Overview

NEUROSCAN provides a complete monitoring, signal-processing, calibration-tracking, and reporting workstation designed for low-cost neonatal hearing screening research. It bridges an **STM32 NUCLEO-F446RE** microcontroller (USB Virtual COM Port / UART) with a **local Flask REST & SSE backend**, **SQLite database**, **immutable SHA-256 waveform archive**, **ReportLab vector PDF engine**, and a **futuristic, zero-CDN medical research UI**.

### Core Engineering Highlights

- **100% Offline-First Operation:** All frontend assets (Bootstrap 5.3.3, Chart.js 4.4.7, `chartjs-plugin-zoom`, Hammer.js, Lucide icons, and Inter / Manrope / IBM Plex Mono `.woff2` fonts) are locally bundled under `app/static/vendor/` with a strict `'self'` Content-Security-Policy.
- **Role-Based Security & Privacy:** Scrypt password hashing, Flask-Login sessions, Flask-WTF CSRF protection, Flask-Limiter authentication throttling (`10/min`), backend-enforced RBAC (`admin`, `researcher`, `reviewer`), guardian contact masking for reviewers, and immutable audit logs.
- **Hardware-Ready Serial Bridge (`app/services/serial_manager.py`):**
  - Thread-safe PySerial reader with COM port discovery and controlled auto-reconnect.
  - Supports **JSON Lines v1.0 sample-block packets** (with optional CRC-16) and a **compact binary frame codec** (`0xAA 0x55` sync + length + sequence ID + CRC-16/CCITT-FALSE).
  - Deduplication, missing-packet, and out-of-order sequence tracking.
  - Independent **`connection_status`** vs. **`acquisition_status`** telemetry.
  - Displays **`WAITING FOR HARDWARE DATA`** when disconnected — never fabricates hardware readings. Simulated data exists *only* in an explicitly toggled Software Demonstration Mode permanently tagged **`SIMULATED DATA`**.
- **Separate ABR & OAE Workstations:**
  - **ABR Monitoring:** Ring-buffered Chart.js oscilloscope (zoom/pan/reset/pause/resume/playback), Raw / Filtered / Averaged / Baseline-Corrected modes, stimulus/averaging/artifact rejection counters, and **manual** Wave I/III/V peak annotations.
  - **OAE Monitoring:** Time-domain microphone waveform, Hann-windowed FFT spectrum, frequency-wise response vs. noise floor, stimulus contamination spectral energy indicator, and calibration-gated units (`dB (rel.)` until valid non-expired acoustic calibration is recorded).
- **Instrument-Verified Calibration Framework (`CalibrationRecord`):**
  - Starts strictly as `NOT_CALIBRATED` with `NULL` fields (no invented defaults).
  - Tracks `NOT_CALIBRATED`, `CALIBRATION_REQUIRED`, `CALIBRATED`, and automatic `CALIBRATION_EXPIRED`.
  - Requires `instrument_id` and measured parameters before unlocking calibrated units.
- **Immutable Waveform Storage & Vector PDF Reports:**
  - Raw CSV recordings are saved in `storage/waveforms/` with SHA-256 checksums; derived/processed waveforms save separately in `storage/processed/` referencing `parent_waveform_id`.
  - ReportLab generates A4 PDF research reports with vector ABR, OAE, and FFT plots, prototype disclaimers, preview/print/download, and reviewer approval/rejection workflow.
- **STM32CubeIDE-Compatible C/HAL Firmware Skeleton (`firmware/`):**
  - Separate configurable `ABR/` and `OAE/` pipelines, portable Cortex-M4 DSP (`SignalProcessing/`), lock-free TX ring buffer (`Communication/` — zero blocking UART calls in ISRs), and DMA double-buffer coordinator (`Core/`).

---

## System Architecture

```text
Electrode / Acoustic Probe Hardware (External AFE & ADC — Required)
                │
                ▼
STM32 NUCLEO-F446RE (firmware/)
  ├── TIM2-triggered DMA double-buffer acquisition
  ├── Separate ABR/ & OAE/ pipelines + Cortex-M4 DSP (biquad, Hann, radix-2 FFT)
  └── Non-blocking TX ring buffer (JSON Lines v1.0 / CRC-16 binary frames)
                │
                ▼  USB Virtual COM Port (USART2, 115200 8N1)
Python Flask Backend (app/)
  ├── SerialManager (schema, CRC-16, sequence & session-binding validation)
  ├── Signal Processing (NumPy FFT, bandpass, MAD noise, artifact & contamination metrics)
  ├── CalibrationRecord (strict physical-unit gating & auto-expiration)
  ├── Immutable CSV Store (storage/waveforms/, storage/processed/ + SHA-256)
  ├── SQLite + SQLAlchemy ORM (instance/neuroscan.sqlite3)
  ├── ReportLab Vector PDF Engine (storage/reports/)
  └── Server-Sent Events (/api/v1/abr/stream, /api/v1/oae/stream, /api/v1/hardware/status/stream)
                │
                ▼  100% Offline Localhost (http://127.0.0.1:5000)
Browser UI (Bootstrap 5 + Chart.js + Zoom + Lucide + Local Fonts)
  └── 15 navigation modules with role-based access control
```

---

## Project Structure

```text
├── run.py                          # Local entry point (http://127.0.0.1:5000)
├── config.py                       # App, security, serial & storage configuration
├── requirements.txt                # Python 3.11+ dependencies
├── .env.example                    # Environment variable template
├── app/
│   ├── __init__.py                 # Flask app factory, CSP headers & error handlers
│   ├── extensions.py               # SQLAlchemy, Migrate, Login, CSRF, Limiter
│   ├── models/                     # Users, Patients, Sessions, ABR/OAE, Waveforms, Reports, Audit, Calibration
│   ├── routes/                     # Auth, Dashboard, Patients, Sessions, ABR, OAE, Hardware, Calibration, History, Reports
│   ├── services/                   # SerialManager, SignalProcessing, WaveformService, ReportService, AuditService
│   ├── templates/                  # 16 Jinja2 templates (login, dashboard, monitors, analysis, admin, etc.)
│   └── static/                     # Local CSS design system, ES6+ JS modules & offline vendor/ bundle
├── firmware/
│   ├── Configuration/              # neuroscan_config.h, acquisition_profiles.h
│   ├── Core/                       # main.h, main.c, stm32f4xx_it.c (DMA double-buffer template)
│   ├── ABR/                        # Stimulus-synced ABR pipeline (raw preserve, filter, artifact, avg)
│   ├── OAE/                        # OAE mic buffering, Hann window, radix-2 FFT
│   ├── Communication/              # Lock-free TX ring buffer, JSON Lines v1.0 & CRC-16 binary framing
│   ├── SignalProcessing/           # Portable C biquad, RMS/SNR, Hann window, radix-2 FFT
│   └── Drivers/                    # Placeholder for CubeMX-generated STM32F4xx_HAL_Driver & CMSIS
├── storage/                        # Runtime waveforms, processed copies, PDFs & SQLite backups
├── tests/                          # 32 automated pytest tests (auth, RBAC, CRUD, serial, CRC, calibration, PDF)
└── docs/                           # Complete engineering documentation
```

---

## Application Modules (15 Sidebar Views)

1. **Overview Dashboard** — Live SQLite KPIs, hardware link, ABR/OAE status cards, daily/monthly/modality charts
2. **Patient Registration** — Coded neonatal IDs (`NS-YYMM-XXXX`), calculated age in days
3. **Patient Records** — Search, sorting, date filter, pagination, archive/restore, CSV export
4. **ABR Monitoring** — Live SSE waveform, processing modes, artifact/sweep readouts, manual Wave I/III/V annotation
5. **OAE Monitoring** — Live mic waveform, FFT spectrum, noise floor, stimulus contamination indicator
6. **Screening Sessions** — Independent ABR & OAE lifecycle management with hardware session binding
7. **Screening Results** — Ear-wise matrix with reviewer-entered observations (no arbitrary clinical thresholds)
8. **Waveform Analysis** — Multi-waveform overlay, non-destructive DSP preview/save, SHA-256 provenance
9. **Patient History** — Longitudinal screening timeline and report archive
10. **Reports** — ReportLab PDF generation, inline preview, print, download, reviewer approval/rejection
11. **Hardware Connection** — COM port scan, connect/disconnect/ping, calibration status, explicit demo simulator
12. **User Management** *(Admin)* — Account lifecycle & role assignment
13. **Audit Logs** *(Admin)* — Immutable event trail across auth, patients, hardware, and reports
14. **System Settings** — Serial defaults, local paths, SQLite backup, password change
15. **Logout** — Safe session termination with audit logging

---

## Quick Start

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 run.py
```

Open **http://127.0.0.1:5000** in your browser. On first launch (empty `users` table), initial local accounts are bootstrapped:

| Role | Username | Initial Password |
|---|---|---|
| Administrator | `admin` | `NeuroScan@2026` |
| Researcher | `researcher` | `Research@2026` |
| Reviewer | `reviewer` | `Review@2026` |

> Change default passwords immediately via **System Settings** before shared or lab use.

---

## Automated Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

**Verified result:** `32 passed` covering authentication & RBAC, CSRF/offline zero-CDN checks, patient CRUD & masking, session lifecycle, JSON Lines sample-block & CRC-16 validation, binary framing corruption detection, missing/out-of-order sequence tracking, calibration expiration & `dB SPL` unit gating, ABR artifact rejection, OAE stimulus contamination ratio, explicit `SIMULATED` ABR/OAE streams, waveform immutability & SHA-256 checks, and ReportLab PDF generation/review.

---

## Current Engineering Status

| Category | Status |
|---|---|
| Full-stack web platform, REST/SSE APIs, RBAC, DB, PDFs | **Implemented & Verified (32/32 tests + live server)** |
| STM32CubeIDE C/HAL firmware skeleton (`firmware/`) | **Implemented (source architecture; pending CubeMX `.ioc` & ARM GCC build)** |
| Physical hardware (NUCLEO-F446RE, AFE, audio ADC, OAE probe, calibrator) | **Not yet connected / required** |
| Simulated ABR/OAE demonstration & test pipelines | **Implemented & explicitly labeled `SIMULATED DATA`** |
| Physical hardware & acoustic calibration verification | **Pending hardware assembly** |
| Clinical validation / IEC 60601-1 safety / auto wave detection | **Out of scope (intentionally disabled)** |

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Hardware Requirements & Audit](docs/hardware_requirements.md)
- [STM32 Serial Protocol (JSON Lines & Binary CRC-16)](docs/serial_protocol.md)
- [ABR Acquisition Pipeline](docs/abr_acquisition.md)
- [OAE Acquisition Pipeline](docs/oae_acquisition.md)
- [Calibration & Validation Framework](docs/calibration_and_validation.md)
- [STM32CubeIDE Firmware Setup](docs/stm32_firmware_setup.md)
- [Hardware & Software Testing Report](docs/hardware_testing.md)
- [Installation & Offline Deployment](docs/installation.md)

---

## License

Academic research prototype — add your preferred license file (e.g., MIT) before public reuse.
