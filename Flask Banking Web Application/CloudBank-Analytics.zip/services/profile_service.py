"""Customer profile viewing, editing, and password change service."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from flask import current_app, g, session
from werkzeug.security import check_password_hash, generate_password_hash

from services.auth_service import EMAIL_REGEX, PHONE_CLEAN_REGEX, PHONE_VALID_REGEX
from services.notification_service import create_notification
from services.repository import EmailAlreadyExistsError, get_repository


def format_account_created_date(iso_ts: str) -> str:
    """Format ISO creation timestamp into readable month/day/year."""
    cleaned = (iso_ts or "").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return "—"


def update_customer_profile(
    user_id: str, form_data: dict[str, str]
) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Validate and update only permitted profile fields (full_name, email, phone)."""
    full_name = " ".join((form_data.get("full_name") or "").split())
    email = (form_data.get("email") or "").strip().lower()
    phone_raw = (form_data.get("phone") or "").strip()
    phone_clean = PHONE_CLEAN_REGEX.sub("", phone_raw)

    errors: dict[str, str] = {}
    if len(full_name) < 2 or len(full_name) > 80:
        errors["full_name"] = "Full name must be between 2 and 80 characters."

    if not email or not EMAIL_REGEX.match(email):
        errors["email"] = "Please enter a valid email address."

    if not phone_clean or not PHONE_VALID_REGEX.match(phone_clean):
        errors["phone"] = "Please enter a valid phone number (10 to 15 digits)."

    if errors:
        return None, errors

    repo = get_repository(current_app.config)
    try:
        updated = repo.update_user_profile(
            user_id=user_id,
            full_name=full_name,
            email=email,
            phone=phone_clean,
        )
    except EmailAlreadyExistsError as exc:
        return None, {"email": str(exc)}

    session["user_name"] = updated["full_name"]
    if hasattr(g, "_current_user"):
        delattr(g, "_current_user")

    create_notification(
        user_id=user_id,
        notif_type="ACCOUNT",
        title="Profile Information Updated",
        message="Your profile information was updated.",
    )

    return {
        "user_id": updated["user_id"],
        "full_name": updated["full_name"],
        "email": updated["email"],
        "phone": updated["phone"],
    }, {}


def change_customer_password(
    user_id: str, form_data: dict[str, str]
) -> dict[str, str]:
    """Verify current password, validate new password strength, and store new hash."""
    current_password = form_data.get("current_password") or ""
    new_password = form_data.get("new_password") or ""
    confirm_password = form_data.get("confirm_new_password") or ""

    errors: dict[str, str] = {}
    repo = get_repository(current_app.config)
    user = repo.get_user_by_id(user_id)
    if not user or not check_password_hash(user["password_hash"], current_password):
        errors["current_password"] = "Current password is incorrect."

    if len(new_password) < 8:
        errors["new_password"] = "New password must be at least 8 characters long."
    elif not re.search(r"[A-Za-z]", new_password) or not re.search(r"[0-9]", new_password):
        errors["new_password"] = "New password must contain at least one letter and one number."
    elif current_password and new_password == current_password:
        errors["new_password"] = "New password must be different from your current password."

    if not confirm_password or new_password != confirm_password:
        errors["confirm_new_password"] = "New passwords do not match."

    if errors:
        return errors

    repo.update_user_password(user_id, generate_password_hash(new_password))
    create_notification(
        user_id=user_id,
        notif_type="SECURITY",
        title="Password Changed",
        message="Your account password was changed successfully.",
    )
    return {}
