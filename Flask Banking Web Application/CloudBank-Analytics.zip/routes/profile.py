"""Customer profile and notifications routes."""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from services.auth_service import get_current_user, login_required
from services.dashboard_service import get_shell_context
from services.notification_service import (
    delete_user_notification,
    list_user_notifications,
    mark_all_as_read,
    mark_as_read,
)
from services.profile_service import (
    change_customer_password,
    format_account_created_date,
    update_customer_profile,
)

profile_bp = Blueprint("profile", __name__)


def _render_profile_page(
    user,
    status_code: int = 200,
    profile_errors: dict | None = None,
    profile_values: dict | None = None,
    profile_success: str | None = None,
    password_errors: dict | None = None,
    password_success: str | None = None,
):
    return (
        render_template(
            "profile.html",
            active_nav="profile",
            current_user=user,
            account_created_date=format_account_created_date(user.get("created_at", "")),
            profile_errors=profile_errors or {},
            profile_values=profile_values or {},
            profile_success=profile_success,
            password_errors=password_errors or {},
            password_success=password_success,
            **get_shell_context(user),
        ),
        status_code,
    )


@profile_bp.route("/profile")
@login_required
def view_profile():
    """Render the logged-in customer's profile page."""
    user = get_current_user()
    return _render_profile_page(user)


@profile_bp.route("/profile/update", methods=["POST"])
@login_required
def update_profile():
    """Validate and save permitted customer profile changes."""
    user = get_current_user()
    updated, errors = update_customer_profile(user["user_id"], request.form)
    if errors or not updated:
        status = 409 if "already in use" in errors.get("email", "").lower() else 400
        return _render_profile_page(
            user,
            status_code=status,
            profile_errors=errors,
            profile_values={
                "full_name": request.form.get("full_name", ""),
                "email": request.form.get("email", ""),
                "phone": request.form.get("phone", ""),
            },
        )

    refreshed = get_current_user()
    return _render_profile_page(
        refreshed,
        status_code=200,
        profile_success="Your profile information has been updated.",
    )


@profile_bp.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    """Verify current password and securely update the customer's password hash."""
    user = get_current_user()
    errors = change_customer_password(user["user_id"], request.form)
    if errors:
        status = 401 if "current_password" in errors else 400
        return _render_profile_page(
            user,
            status_code=status,
            password_errors=errors,
        )

    return _render_profile_page(
        user,
        status_code=200,
        password_success="Your password has been updated securely.",
    )


@profile_bp.route("/notifications")
@login_required
def notifications():
    """Display the logged-in customer's notifications center."""
    user = get_current_user()
    items, unread_count = list_user_notifications(user["user_id"])
    return render_template(
        "notifications.html",
        active_nav="notifications",
        current_user=user,
        notifications=items,
        unread_count=unread_count,
        **get_shell_context(user),
    )


@profile_bp.route("/notifications/<notification_id>/read", methods=["POST"])
@login_required
def mark_single_notification_read(notification_id: str):
    """Mark one user-owned notification as read."""
    user = get_current_user()
    updated = mark_as_read(user["user_id"], notification_id)
    if not updated:
        flash("Notification not found.", "warning")
    return redirect(url_for("profile.notifications"))


@profile_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    """Mark all notifications belonging to the logged-in customer as read."""
    user = get_current_user()
    count = mark_all_as_read(user["user_id"])
    if count > 0:
        flash(f"Marked {count} notification(s) as read.", "success")
    return redirect(url_for("profile.notifications"))


@profile_bp.route("/notifications/<notification_id>/delete", methods=["POST"])
@login_required
def remove_single_notification(notification_id: str):
    """Delete one user-owned notification."""
    user = get_current_user()
    deleted = delete_user_notification(user["user_id"], notification_id)
    if not deleted:
        flash("Notification not found.", "warning")
    else:
        flash("Notification removed.", "info")
    return redirect(url_for("profile.notifications"))
