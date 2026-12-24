# NEUROSCAN System Architecture

```text
STM32 NUCLEO-F446RE (USB Virtual COM Port, JSON Lines)
            │
            ▼
PySerial Background Reader Thread (SerialManager)
  - Strict JSON schema & unit validation
  - Session/patient binding (prevents cross-patient mixing)
  - Deduplication by (session_id, message_id)
  - Separate bounded ring buffers for ABR & OAE
            │
            ├──► Server-Sent Events (/api/v1/abr/stream, /api/v1/oae/stream, /api/v1/hardware/status/stream)
            │              └──► Offline Browser UI (Chart.js + Zoom + Lucide + Bootstrap 5)
            │
            ├──► NumPy Signal Processing (app/services/signal_processing.py)
            │              ├── Baseline correction (mean / linear detrend)
            │              ├── Cosine-tapered FFT bandpass filter
            │              ├── Centered moving-average smoothing
            │              ├── MAD high-frequency noise estimator & SNR (dB)
            │              └── Hann-windowed single-sided FFT spectrum (rel. dB or calibrated dB SPL)
            │
            ├──► Immutable File Storage (storage/waveforms/*.csv & storage/processed/*.csv + SHA-256)
            ├──► SQLite Database via SQLAlchemy ORM (instance/neuroscan.sqlite3)
            └──► ReportLab Vector PDF Generator (storage/reports/*.pdf)
```

## Security Architecture

- **Authentication:** Flask-Login + Werkzeug `scrypt` password hashing.
- **CSRF Protection:** Flask-WTF `CSRFProtect` enforced on all state-changing endpoints; JS passes `X-CSRFToken`.
- **Rate Limiting:** Flask-Limiter (`10 per minute` on `/api/v1/auth/login`, `200 per minute` default).
- **Authorization:** Backend `@roles_required(...)` decorators enforce `admin`, `researcher`, and `reviewer` rules on every API route and protected page.
- **Offline CSP:** Content-Security-Policy restricts scripts, styles, fonts, images, and connections to `'self'` only.
- **Hardware Isolation:** Browser JS never opens WebSerial/WebUSB; `Permissions-Policy` explicitly disables `serial=(), usb=(), microphone=(), camera=()`.
- **Data Minimization:** Guardian contact field is masked (`*** Restricted ***`) for reviewer accounts.

