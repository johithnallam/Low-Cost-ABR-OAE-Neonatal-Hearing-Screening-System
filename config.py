"""NEUROSCAN configuration module."""

from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
STORAGE_DIR = BASE_DIR / "storage"
WAVEFORM_DIR = STORAGE_DIR / "waveforms"
PROCESSED_DIR = STORAGE_DIR / "processed"
REPORT_DIR = STORAGE_DIR / "reports"
BACKUP_DIR = STORAGE_DIR / "backups"


def _load_or_create_secret_key() -> str:
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    key_file = INSTANCE_DIR / ".secret_key"
    if key_file.exists():
        stored = key_file.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            return stored
    generated = secrets.token_hex(32)
    try:
        key_file.write_text(generated, encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
    except OSError:
        pass
    return generated


class BaseConfig:
    """Shared base configuration for NEUROSCAN."""

    APP_NAME = "NEUROSCAN"
    APP_SUBTITLE = "Advanced Neonatal Hearing Research & Monitoring Platform"
    APP_VERSION = "1.0.0-prototype"
    RESEARCH_CENTRE = os.environ.get("NEUROSCAN_CENTRE_ID", "NS-LAB-01")

    SECRET_KEY = _load_or_create_secret_key()

    INSTANCE_DIR = INSTANCE_DIR
    STORAGE_DIR = STORAGE_DIR
    WAVEFORM_DIR = WAVEFORM_DIR
    PROCESSED_DIR = PROCESSED_DIR
    REPORT_DIR = REPORT_DIR
    BACKUP_DIR = BACKUP_DIR

    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{(INSTANCE_DIR / 'neuroscan.sqlite3').as_posix()}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"check_same_thread": False, "timeout": 15},
        "pool_pre_ping": True,
    }

    # Security & session settings
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("NEUROSCAN_HTTPS", "0") == "1"
    SESSION_COOKIE_NAME = "neuroscan_session"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    PERMANENT_SESSION_LIFETIME = timedelta(
        minutes=int(os.environ.get("NEUROSCAN_SESSION_TIMEOUT_MIN", "60"))
    )

    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600
    WTF_CSRF_HEADERS = ["X-CSRFToken", "X-CSRF-Token"]

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    # Rate limiting (local in-memory storage for offline operation)
    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_DEFAULT = "200 per minute"

    # Serial hardware configuration
    SERIAL_DEFAULT_BAUD = int(os.environ.get("NEUROSCAN_SERIAL_BAUD", "115200"))
    SERIAL_ALLOWED_BAUDS = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
    SERIAL_READ_TIMEOUT = float(os.environ.get("NEUROSCAN_SERIAL_TIMEOUT", "1.0"))
    SERIAL_MAX_PACKET_BYTES = int(os.environ.get("NEUROSCAN_SERIAL_MAX_PACKET_BYTES", "4096"))
    SERIAL_RECONNECT_INTERVAL = float(os.environ.get("NEUROSCAN_RECONNECT_INTERVAL", "3.0"))
    SERIAL_QUEUE_MAXSIZE = 4096

    # Runtime buffers
    LIVE_BUFFER_MAX_SAMPLES = 2000

    # Strict hardware integrity policy: simulated data is disabled by default
    # and can only be toggled explicitly inside the software demo mode.
    ALLOW_DEMO_SIMULATOR = True

    # Bootstrap admin credentials (only used when DB has zero users)
    BOOTSTRAP_ADMIN_USER = os.environ.get("NEUROSCAN_BOOTSTRAP_ADMIN_USER", "admin")
    BOOTSTRAP_ADMIN_PASSWORD = os.environ.get("NEUROSCAN_BOOTSTRAP_ADMIN_PASSWORD", "")

    # Pagination
    DEFAULT_PAGE_SIZE = 20
    MAX_PAGE_SIZE = 100

    JSON_SORT_KEYS = False


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    TESTING = False


class TestingConfig(BaseConfig):
    DEBUG = False
    TESTING = True
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"check_same_thread": False}}
    SERVER_NAME = None


class ProductionConfig(BaseConfig):
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = os.environ.get("NEUROSCAN_HTTPS", "1") == "1"


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}

