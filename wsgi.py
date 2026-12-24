"""WSGI entry point for production deployment (Gunicorn / Railway / Render)."""

from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()

from app import create_app

app = create_app(os.environ.get("NEUROSCAN_ENV", "production"))
