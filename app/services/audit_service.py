"""Audit logging service for NEUROSCAN."""

from __future__ import annotations

import json
from typing import Any

from flask import has_request_context, request
from flask_login import current_user

from app.extensions import db
from app.models import AuditLog


def log_audit(
    action: str,
    entity_type: str,
    entity_id: Any = None,
    details: dict[str, Any] | str | None = None,
    user_id: int | None = None,
    username: str | None = None,
    commit: bool = True,
) -> AuditLog:
    """Record an auditable event in SQLite without raising on serialization quirks."""
    actor_id = user_id
    actor_name = username
    ip_addr = None

    if has_request_context():
        ip_addr = request.headers.get("X-Forwarded-For", request.remote_addr or "")
        if ip_addr and "," in ip_addr:
            ip_addr = ip_addr.split(",", 1)[0].strip()
        if actor_id is None and current_user and getattr(current_user, "is_authenticated", False):
            actor_id = current_user.id
            actor_name = current_user.username

    if actor_name is None:
        actor_name = "system"

    if isinstance(details, (dict, list)):
        details_text = json.dumps(details, default=str)
    elif details is None:
        details_text = "{}"
    else:
        details_text = str(details)

    entry = AuditLog(
        user_id=actor_id,
        username_snapshot=actor_name[:64],
        action=action[:64],
        entity_type=entity_type[:40],
        entity_id=str(entity_id)[:64] if entity_id is not None else None,
        ip_address=ip_addr[:45] if ip_addr else None,
        details=details_text,
    )
    db.session.add(entry)
    if commit:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    return entry

