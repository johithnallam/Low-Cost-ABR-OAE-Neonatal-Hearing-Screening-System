"""Authentication, session management, and administrator user-management routes."""

from __future__ import annotations

from flask import Blueprint, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db, limiter
from app.models import ROLE_ADMIN, ROLE_RESEARCHER, VALID_ROLES, User, utcnow
from app.routes import api_error, api_ok, json_body, roles_required
from app.services.audit_service import log_audit

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET"])
def login_page():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.overview"))
    return render_template("login.html")


@auth_bp.route("/logout", methods=["GET", "POST"])
@login_required
def logout_page():
    uname = current_user.username
    uid = current_user.id
    logout_user()
    session.clear()
    log_audit("LOGOUT", "User", uid, {"username": uname}, user_id=uid, username=uname)
    return redirect(url_for("auth.login_page"))


@auth_bp.route("/api/v1/auth/login", methods=["POST"])
@limiter.limit("10 per minute")
def api_login():
    data = json_body()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    remember = bool(data.get("remember", False))

    if not username or not password:
        return api_error("Username and password are required.", 400, "MISSING_CREDENTIALS")

    user = User.query.filter_by(username=username).first()
    if user is None or not user.check_password(password):
        log_audit("LOGIN_FAILED", "User", username, {"reason": "invalid_credentials"}, username=username)
        return api_error("Invalid username or password.", 401, "INVALID_CREDENTIALS")

    if not user.is_active:
        log_audit("LOGIN_BLOCKED", "User", user.id, {"reason": "inactive_account"}, user_id=user.id, username=user.username)
        return api_error("This account has been deactivated. Contact an administrator.", 403, "ACCOUNT_INACTIVE")

    login_user(user, remember=remember)
    session.permanent = True
    user.last_login = utcnow()
    db.session.commit()

    log_audit("LOGIN_SUCCESS", "User", user.id, {"role": user.role}, user_id=user.id, username=user.username)
    return api_ok(user.to_dict(), redirect_url=url_for("dashboard.overview"))


@auth_bp.route("/api/v1/auth/logout", methods=["POST"])
@login_required
def api_logout():
    uid = current_user.id
    uname = current_user.username
    logout_user()
    session.clear()
    log_audit("LOGOUT", "User", uid, {"via": "api"}, user_id=uid, username=uname)
    return api_ok({"message": "Logged out successfully."})


@auth_bp.route("/api/v1/auth/me", methods=["GET"])
@login_required
def api_me():
    return api_ok(current_user.to_dict())


@auth_bp.route("/api/v1/auth/change-password", methods=["POST"])
@login_required
def api_change_password():
    data = json_body()
    current_pw = str(data.get("current_password", ""))
    new_pw = str(data.get("new_password", ""))

    if not current_user.check_password(current_pw):
        return api_error("Current password is incorrect.", 400, "INVALID_PASSWORD")
    if len(new_pw) < 8:
        return api_error("New password must be at least 8 characters long.", 400, "WEAK_PASSWORD")

    current_user.set_password(new_pw)
    current_user.must_change_password = False
    db.session.commit()
    log_audit("PASSWORD_CHANGED", "User", current_user.id, {"username": current_user.username})
    return api_ok({"message": "Password updated successfully."})


# ------------------------------------------------------------------
# Admin User Management API
# ------------------------------------------------------------------
@auth_bp.route("/api/v1/users", methods=["GET"])
@login_required
@roles_required(ROLE_ADMIN)
def api_list_users():
    users = User.query.order_by(User.created_at.asc()).all()
    return api_ok([u.to_dict() for u in users])


@auth_bp.route("/api/v1/users", methods=["POST"])
@login_required
@roles_required(ROLE_ADMIN)
def api_create_user():
    data = json_body()
    username = str(data.get("username", "")).strip()
    full_name = str(data.get("full_name", "")).strip()
    email = str(data.get("email", "")).strip()
    password = str(data.get("password", ""))
    role = str(data.get("role", ROLE_RESEARCHER)).strip().lower()

    if len(username) < 3 or len(username) > 64:
        return api_error("Username must be between 3 and 64 characters.", 400)
    if not username.replace("_", "").replace(".", "").replace("-", "").isalnum():
        return api_error("Username may only contain letters, numbers, '.', '-', and '_'.", 400)
    if len(password) < 8:
        return api_error("Password must be at least 8 characters long.", 400)
    if role not in VALID_ROLES:
        return api_error(f"Invalid role. Allowed: {', '.join(VALID_ROLES)}", 400)
    if User.query.filter_by(username=username).first():
        return api_error("Username already exists.", 409, "DUPLICATE_USERNAME")

    user = User(
        username=username,
        full_name=full_name or username,
        email=email or None,
        role=role,
        is_active=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    log_audit("USER_CREATED", "User", user.id, {"username": username, "role": role})
    return api_ok(user.to_dict(), 201)


@auth_bp.route("/api/v1/users/<int:user_id>", methods=["PUT"])
@login_required
@roles_required(ROLE_ADMIN)
def api_update_user(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        return api_error("User not found.", 404, "NOT_FOUND")
    data = json_body()

    if "full_name" in data:
        user.full_name = str(data["full_name"]).strip()[:120]
    if "email" in data:
        user.email = str(data["email"]).strip()[:120] or None
    if "role" in data:
        role = str(data["role"]).strip().lower()
        if role not in VALID_ROLES:
            return api_error("Invalid role.", 400)
        if user.id == current_user.id and role != ROLE_ADMIN:
            return api_error("Cannot remove your own administrator role.", 400)
        user.role = role
    if "is_active" in data:
        active = bool(data["is_active"])
        if user.id == current_user.id and not active:
            return api_error("Cannot deactivate your own account.", 400)
        user.is_active = active
    if data.get("reset_password"):
        new_pw = str(data["reset_password"])
        if len(new_pw) < 8:
            return api_error("Password must be at least 8 characters.", 400)
        user.set_password(new_pw)

    db.session.commit()
    log_audit("USER_UPDATED", "User", user.id, {"username": user.username, "role": user.role, "is_active": user.is_active})
    return api_ok(user.to_dict())


@auth_bp.route("/api/v1/users/<int:user_id>", methods=["DELETE"])
@login_required
@roles_required(ROLE_ADMIN)
def api_delete_user(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        return api_error("User not found.", 404, "NOT_FOUND")
    if user.id == current_user.id:
        return api_error("Cannot delete your own account.", 400)
    uname = user.username
    db.session.delete(user)
    db.session.commit()
    log_audit("USER_DELETED", "User", user_id, {"username": uname})
    return api_ok({"deleted": user_id})

