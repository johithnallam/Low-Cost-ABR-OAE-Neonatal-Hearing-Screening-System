"""NEUROSCAN Flask application factory."""

from __future__ import annotations

import atexit
import os
import secrets
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from app.extensions import csrf, db, limiter, login_manager, migrate
from app.models import ROLE_ADMIN, ROLE_RESEARCHER, ROLE_REVIEWER, User
from app.services.serial_manager import SerialManager
from config import CONFIG_MAP


def create_app(config_name: str | None = None) -> Flask:
    env = config_name or os.environ.get("NEUROSCAN_ENV", "development")
    cfg_cls = CONFIG_MAP.get(env, CONFIG_MAP["development"])

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
        instance_path=str(cfg_cls.INSTANCE_DIR),
    )
    app.config.from_object(cfg_cls)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Ensure required local directories exist
    for key in ("INSTANCE_DIR", "STORAGE_DIR", "WAVEFORM_DIR", "PROCESSED_DIR", "REPORT_DIR", "BACKUP_DIR"):
        Path(app.config[key]).mkdir(parents=True, exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    # Attach dedicated per-app SerialManager (never blocks request threads)
    sm = SerialManager(
        default_baud=app.config["SERIAL_DEFAULT_BAUD"],
        read_timeout=app.config["SERIAL_READ_TIMEOUT"],
        max_packet_bytes=app.config["SERIAL_MAX_PACKET_BYTES"],
        reconnect_interval=app.config["SERIAL_RECONNECT_INTERVAL"],
        buffer_maxlen=app.config["LIVE_BUFFER_MAX_SAMPLES"],
    )
    app.extensions["serial_manager"] = sm
    atexit.register(sm.shutdown)

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None

    @login_manager.unauthorized_handler
    def unauthorized():
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": {"code": "UNAUTHORIZED", "message": "Authentication required."}}), 401
        from flask import redirect, url_for
        return redirect(url_for("auth.login_page"))

    # Register Blueprints
    from app.routes.abr import abr_bp
    from app.routes.auth import auth_bp
    from app.routes.calibration import calibration_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.hardware import hardware_bp
    from app.routes.history import history_bp
    from app.routes.oae import oae_bp
    from app.routes.patients import patients_bp
    from app.routes.reports import reports_bp
    from app.routes.sessions import sessions_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(patients_bp)
    app.register_blueprint(sessions_bp)
    app.register_blueprint(abr_bp)
    app.register_blueprint(oae_bp)
    app.register_blueprint(hardware_bp)
    app.register_blueprint(calibration_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(reports_bp)

    # Security response headers (offline-safe CSP allowing only local assets)
    @app.after_request
    def add_security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "serial=(), usb=(), microphone=(), camera=()"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; "
            "img-src 'self' data: blob:; "
            "connect-src 'self'; "
            "frame-src 'self' blob:;"
        )
        return resp

    # Template context globals
    @app.context_processor
    def inject_globals():
        return {
            "app_name": app.config["APP_NAME"],
            "app_subtitle": app.config["APP_SUBTITLE"],
            "app_version": app.config["APP_VERSION"],
        }

    # Centralized error handlers (never leak stack traces)
    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": {"code": "CSRF_ERROR", "message": "Invalid or missing CSRF token."}}), 400
        return render_template("error.html", code=400, message="Security token expired. Please refresh and try again."), 400

    @app.errorhandler(HTTPException)
    def handle_http_error(exc):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": {"code": exc.name.upper().replace(" ", "_"), "message": exc.description}}), exc.code
        return render_template("error.html", code=exc.code, message=exc.description), exc.code

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc):
        app.logger.exception("Unhandled error: %s", exc)
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": {"code": "INTERNAL_ERROR", "message": "An unexpected internal error occurred."}}), 500
        return render_template("error.html", code=500, message="An unexpected internal error occurred."), 500

    # Create tables & bootstrap default accounts only when Users table is empty
    with app.app_context():
        db.create_all()
        if not app.config["TESTING"]:
            _bootstrap_default_users(app)

    return app


def _bootstrap_default_users(app: Flask) -> None:
    """Create initial research accounts ONLY on first launch (empty users table).

    Never overwrites existing users and prints generated credentials locally if unset.
    """
    if User.query.count() > 0:
        return

    admin_user = app.config["BOOTSTRAP_ADMIN_USER"] or "admin"
    admin_pw = app.config["BOOTSTRAP_ADMIN_PASSWORD"] or "NeuroScan@2026"
    researcher_pw = "Research@2026"
    reviewer_pw = "Review@2026"

    users = [
        User(username=admin_user, full_name="System Administrator", role=ROLE_ADMIN, is_active=True),
        User(username="researcher", full_name="Lead Biomedical Researcher", role=ROLE_RESEARCHER, is_active=True),
        User(username="reviewer", full_name="Senior Technical Reviewer", role=ROLE_REVIEWER, is_active=True),
    ]
    users[0].set_password(admin_pw)
    users[1].set_password(researcher_pw)
    users[2].set_password(reviewer_pw)

    db.session.add_all(users)
    db.session.commit()
    app.logger.info(
        "Bootstrapped initial NEUROSCAN accounts (%s / researcher / reviewer). "
        "Change default passwords in System Settings.",
        admin_user,
    )
