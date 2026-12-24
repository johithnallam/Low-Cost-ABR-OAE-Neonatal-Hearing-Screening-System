"""Shared pytest fixtures for NEUROSCAN automated tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import ROLE_ADMIN, ROLE_RESEARCHER, ROLE_REVIEWER, User


@pytest.fixture()
def app(tmp_path):
    application = create_app("testing")
    application.config.update(
        STORAGE_DIR=tmp_path / "storage",
        WAVEFORM_DIR=tmp_path / "storage" / "waveforms",
        PROCESSED_DIR=tmp_path / "storage" / "processed",
        REPORT_DIR=tmp_path / "storage" / "reports",
        BACKUP_DIR=tmp_path / "storage" / "backups",
    )
    for k in ("STORAGE_DIR", "WAVEFORM_DIR", "PROCESSED_DIR", "REPORT_DIR", "BACKUP_DIR"):
        Path(application.config[k]).mkdir(parents=True, exist_ok=True)

    with application.app_context():
        db.drop_all()
        db.create_all()

        admin = User(username="admin", full_name="Admin User", role=ROLE_ADMIN, is_active=True)
        admin.set_password("AdminPass123!")
        researcher = User(username="researcher", full_name="Researcher User", role=ROLE_RESEARCHER, is_active=True)
        researcher.set_password("ResearchPass123!")
        reviewer = User(username="reviewer", full_name="Reviewer User", role=ROLE_REVIEWER, is_active=True)
        reviewer.set_password("ReviewPass123!")
        disabled = User(username="disabled", full_name="Disabled User", role=ROLE_RESEARCHER, is_active=False)
        disabled.set_password("DisabledPass123!")

        db.session.add_all([admin, researcher, reviewer, disabled])
        db.session.commit()

        yield application

        application.extensions["serial_manager"].shutdown()
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def login_as(client, username: str, password: str):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})

