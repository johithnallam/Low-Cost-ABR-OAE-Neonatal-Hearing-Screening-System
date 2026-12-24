"""Local entry point for NEUROSCAN."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

from app import create_app

app = create_app(os.environ.get("NEUROSCAN_ENV", "development"))

if __name__ == "__main__":
    host = os.environ.get("NEUROSCAN_HOST", "127.0.0.1")
    port = int(os.environ.get("NEUROSCAN_PORT", "5000"))
    debug = app.config.get("DEBUG", False)
    app.run(host=host, port=port, debug=debug, threaded=True, use_reloader=False)

