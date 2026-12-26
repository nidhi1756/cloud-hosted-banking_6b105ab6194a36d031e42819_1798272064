"""Authentication, validation, and session protection logic."""

from __future__ import annotations

import re
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from functools import wraps
from typing import Any

from flask import current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from services.repository import EmailAlreadyExistsError, get_repository

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_CLEAN_REGEX = re.compile(r"[\s\-()]")
PHONE_VALID_REGEX = re.compile(r"^\+?[0-9]{10,15}$")

# Simple in-memory login rate limiter keyed by client IP
_FAILED_LOGIN_ATTEMPTS: dict[str, list[float]] = defaultdict(list)


def clear_rate_limit_store() -> None:
    """Reset the in-memory login attempt tracker (used by tests)."""
    _FAILED_LOGIN_ATTEMPTS.clear()


def _prune_attempts(key: str, window_seconds: int) -> list[float]:
    now = time.monotonic()
    recent = [ts for ts in _FAILED_LOGIN_ATTEMPTS.get(key, []) if now - ts < window_seconds]
    _FAILED_LOGIN_ATTEMPTS[key] = recent
    return recent


def is_login_rate_limited(client_key: str) -> bool:
    """Check whether the caller exceeded login attempt thresholds."""
    max_attempts = current_app.config.get("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5)
    window = current_app.config.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)
    return len(_prune_attempts(client_key, window)) >= max_attempts


def record_failed_login(client_key: str) -> None:
    """Record a failed login timestamp for rate limiting."""
    window = current_app.config.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300)
    recent = _prune_attempts(client_key, window)
    recent.append(time.monotonic())
    _FAILED_LOGIN_ATTEMPTS[client_key] = recent


def clear_failed_logins(client_key: str) -> None:
    """Clear rate-limit history after a successful login."""
    _FAILED_LOGIN_ATTEMPTS.pop(client_key, None)


def validate_registration_input(form_data: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Validate and normalize registration fields.

    Returns (cleaned_data, field_errors).
    """
    full_name = " ".join((form_data.get("full_name") or "").split())
    email = (form_data.get("email") or "").strip().lower()
    phone_raw = (form_data.get("phone") or "").strip()
    phone_clean = PHONE_CLEAN_REGEX.sub("", phone_raw)
    password = form_data.get("password") or ""
    confirm_password = form_data.get("confirm_password") or ""

    errors: dict[str, str] = {}

    if len(full_name) < 2 or len(full_name) > 80:
        errors["full_name"] = "Full name must be between 2 and 80 characters."

    if not email or not EMAIL_REGEX.match(email):
        errors["email"] = "Please enter a valid email address."

    if not phone_clean or not PHONE_VALID_REGEX.match(phone_clean):
        errors["phone"] = "Please enter a valid phone number (10 to 15 digits)."

    if len(password) < 8:
        errors["password"] = "Password must be at least 8 characters long."
    elif not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        errors["password"] = "Password must contain at least one letter and one number."

    if not confirm_password or password != confirm_password:
        errors["confirm_password"] = "Passwords do not match."

    cleaned = {
        "full_name": full_name,
        "email": email,
        "phone": phone_clean,
        "password": password,
    }
    return cleaned, errors


def _generate_account_number() -> str:
    """Generate a unique simulated CloudBank account number."""
    digits = "".join(str(secrets.randbelow(10)) for _ in range(10))
    return f"CB{digits}"


def register_customer(form_data: dict[str, str]) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Validate input, hash password, and persist a new customer and account."""
    cleaned, errors = validate_registration_input(form_data)
    if errors:
        return None, errors

    repo = get_repository(current_app.config)
    now_iso = datetime.now(timezone.utc).isoformat()
    user_id = f"USR-{uuid.uuid4().hex[:12].upper()}"
    account_id = f"ACC-{uuid.uuid4().hex[:12].upper()}"
    account_number = _generate_account_number()

    user_record = {
        "user_id": user_id,
        "full_name": cleaned["full_name"],
        "email": cleaned["email"],
        "phone": cleaned["phone"],
        "password_hash": generate_password_hash(cleaned["password"]),
        "created_at": now_iso,
    }
    account_record = {
        "account_id": account_id,
        "user_id": user_id,
        "account_number": account_number,
        "balance_paise": 0,
        "currency": "INR",
        "status": "ACTIVE",
        "created_at": now_iso,
    }
    welcome_notification = {
        "notification_id": f"NTF-{uuid.uuid4().hex[:12].upper()}",
        "user_id": user_id,
        "title": "Welcome to CloudBank Analytics",
        "message": f"Your digital banking account ({account_number}) is active and ready.",
        "notif_type": "ACCOUNT",
        "created_at": now_iso,
    }

    try:
        repo.create_user_with_account(user_record, account_record, welcome_notification)
    except EmailAlreadyExistsError as exc:
        return None, {"email": str(exc)}

    return {
        "user_id": user_id,
        "full_name": cleaned["full_name"],
        "email": cleaned["email"],
        "account_number": account_number,
    }, {}


def authenticate_customer(email: str, password: str) -> tuple[dict[str, Any] | None, str | None]:
    """Verify email and password against stored hash.

    Returns (user_with_account, error_message).
    """
    normalized_email = (email or "").strip().lower()
    if not normalized_email or not EMAIL_REGEX.match(normalized_email):
        return None, "Please enter a valid email address."
    if not password:
        return None, "Please enter your password."

    repo = get_repository(current_app.config)
    user = repo.get_user_by_email(normalized_email)
    if not user or not check_password_hash(user["password_hash"], password):
        return None, "Invalid email address or password."

    account = repo.get_account_by_user_id(user["user_id"])
    repo.update_last_login(user["user_id"])

    safe_user = {
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "phone": user["phone"],
        "created_at": user["created_at"],
        "account_number": account["account_number"] if account else "",
        "account_id": account["account_id"] if account else "",
    }
    return safe_user, None


def get_current_user() -> dict[str, Any] | None:
    """Return the currently authenticated user (never containing password_hash)."""
    if hasattr(g, "_current_user"):
        return g._current_user

    user_id = session.get("user_id")
    if not user_id:
        g._current_user = None
        return None

    repo = get_repository(current_app.config)
    user = repo.get_user_by_id(user_id)
    if not user:
        g._current_user = None
        return None

    account = repo.get_account_by_user_id(user_id)
    g._current_user = {
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "phone": user["phone"],
        "created_at": user["created_at"],
        "account_id": account["account_id"] if account else "",
        "account_number": account["account_number"] if account else "",
        "account_type": account.get("account_type", "Digital Savings") if account else "Digital Savings",
        "account_status": account.get("status", "ACTIVE") if account else "ACTIVE",
        "balance_paise": int(account["balance_paise"]) if account else 0,
    }
    return g._current_user


def login_required(view):
    """Protect authenticated routes by requiring a valid customer session."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = get_current_user()
        if not user:
            session.pop("user_id", None)
            flash("Please log in to access your CloudBank account.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view
