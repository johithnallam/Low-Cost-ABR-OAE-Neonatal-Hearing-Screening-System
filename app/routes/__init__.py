"""Shared authorization and JSON response helpers for routes."""

from __future__ import annotations

from functools import wraps
from typing import Any

from flask import jsonify, request
from flask_login import current_user


def api_error(message: str, status_code: int = 400, code: str = "BAD_REQUEST"):
    return jsonify({"ok": False, "error": {"code": code, "message": message}}), status_code


def api_ok(data: Any = None, status_code: int = 200, **meta):
    payload: dict[str, Any] = {"ok": True}
    if data is not None:
        payload["data"] = data
    payload.update(meta)
    return jsonify(payload), status_code


def roles_required(*allowed_roles: str):
    """Backend RBAC enforcement decorator."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return api_error("Authentication required.", 401, "UNAUTHORIZED")
            if not current_user.is_active:
                return api_error("Account is disabled.", 403, "ACCOUNT_DISABLED")
            if current_user.role not in allowed_roles:
                return api_error(
                    f"Insufficient permissions. Required role: {', '.join(allowed_roles)}.",
                    403,
                    "FORBIDDEN",
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def json_body() -> dict[str, Any]:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}

