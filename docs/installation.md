# NEUROSCAN Installation & Offline Deployment Guide

## Prerequisites

- Python **3.11+** (tested on Python 3.12.10, Windows 11)
- USB cable & ST-Link Virtual COM Port drivers for STM32 NUCLEO-F446RE (Windows usually installs automatically)

## Step-by-Step Setup (Windows PowerShell)

```powershell
cd neuroscan
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe run.py
```

Open `http://127.0.0.1:5000` in Chrome, Edge, or Firefox.

## Step-by-Step Setup (Linux)

```bash
cd neuroscan
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python3 run.py
```

On Linux, grant your user serial port access (`dialout` group):

```bash
sudo usermod -aG dialout $USER
```

## Verifying Offline Operation

All frontend libraries and fonts are already stored inside `app/static/vendor/`:

- `bootstrap/bootstrap.min.css`, `bootstrap/bootstrap.bundle.min.js`
- `chartjs/chart.umd.min.js`, `chartjs/hammer.min.js`, `chartjs/chartjs-plugin-zoom.min.js`
- `lucide/lucide.min.js`
- `fonts/fonts.css` + local `.woff2` files for **Inter**, **Manrope**, and **IBM Plex Mono**

After Python packages are installed, disconnect from the internet and verify all pages load cleanly with zero console network errors.

## Backups

Administrators can create point-in-time SQLite backups from **System Settings → Create SQLite Backup**, saved to `storage/backups/`.

