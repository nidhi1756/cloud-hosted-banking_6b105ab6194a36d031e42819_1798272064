"""Landing, authentication, and registration routes."""

from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from services.auth_service import (
    EMAIL_REGEX,
    authenticate_customer,
    clear_failed_logins,
    get_current_user,
    is_login_rate_limited,
    record_failed_login,
    register_customer,
)
from services.notification_service import create_notification
from services.repository import get_repository

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect_url(target: str | None) -> bool:
    """Allow only relative in-app paths to prevent open redirects."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//")


@auth_bp.route("/")
def index():
    """Render the CloudBank Analytics landing page."""
    return render_template("index.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing customer and start a secure session."""
    if get_current_user():
        return redirect(url_for("dashboard.overview"))

    next_url = request.args.get("next") or request.form.get("next") or ""
    if not _is_safe_redirect_url(next_url):
        next_url = ""

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        remember_me = bool(request.form.get("remember_me"))
        client_key = request.remote_addr or "unknown"

        if is_login_rate_limited(client_key):
            return (
                render_template(
                    "login.html",
                    email=email,
                    remember_me=remember_me,
                    next_url=next_url,
                    error="Too many failed login attempts. Please wait a few minutes and try again.",
                ),
                429,
            )

        user, error = authenticate_customer(email, password)
        if error or not user:
            record_failed_login(client_key)
            if email and EMAIL_REGEX.match(email):
                existing = get_repository(current_app.config).get_user_by_email(email)
                if existing:
                    create_notification(
                        user_id=existing["user_id"],
                        notif_type="SECURITY",
                        title="Unusual Login Attempt Detected",
                        message="An unsuccessful sign-in attempt was detected on your account.",
                    )
            return (
                render_template(
                    "login.html",
                    email=email,
                    remember_me=remember_me,
                    next_url=next_url,
                    error=error or "Invalid email address or password.",
                ),
                401,
            )

        clear_failed_logins(client_key)
        session.clear()
        session["user_id"] = user["user_id"]
        session["user_name"] = user["full_name"]
        session["account_number"] = user["account_number"]
        session.permanent = remember_me

        flash(f"Welcome back, {user['full_name']}!", "success")
        return redirect(next_url or url_for("dashboard.overview"))

    return render_template("login.html", email="", remember_me=False, next_url=next_url, error=None)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Validate and register a new customer with an initial banking account."""
    if get_current_user():
        return redirect(url_for("dashboard.overview"))

    if request.method == "POST":
        form_values = {
            "full_name": request.form.get("full_name", ""),
            "email": request.form.get("email", ""),
            "phone": request.form.get("phone", ""),
        }
        created, errors = register_customer(request.form)
        if errors or not created:
            status_code = 409 if "already exists" in errors.get("email", "").lower() else 400
            return (
                render_template("register.html", form_values=form_values, errors=errors),
                status_code,
            )

        flash(
            f"Account created successfully! Your account number is {created['account_number']}. Please log in.",
            "success",
        )
        return redirect(url_for("auth.login"))

    return render_template("register.html", form_values={}, errors={})


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear the authenticated session and return to login."""
    session.clear()
    flash("You have been securely logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Render and handle the password reset request screen."""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if not email or not EMAIL_REGEX.match(email):
            return (
                render_template(
                    "forgot_password.html",
                    email=email,
                    error="Please enter a valid email address.",
                    submitted=False,
                ),
                400,
            )
        return render_template("forgot_password.html", email=email, error=None, submitted=True)

    return render_template("forgot_password.html", email="", error=None, submitted=False)


@auth_bp.route("/oauth/<provider>")
def oauth_unavailable(provider: str):
    """Guard route for optional OAuth buttons when provider credentials are configured."""
    flash(f"{provider.title()} sign-in requires OAuth client integration.", "info")
    return redirect(url_for("auth.login"))
