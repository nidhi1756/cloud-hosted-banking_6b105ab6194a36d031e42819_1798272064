"""Customer dashboard and account overview routes."""

from flask import Blueprint, render_template

from services.auth_service import get_current_user, login_required
from services.dashboard_service import get_dashboard_context

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def overview():
    """Render the authenticated customer's live banking dashboard."""
    user = get_current_user()
    ctx = get_dashboard_context(user)
    return render_template(
        "dashboard.html",
        active_nav="dashboard",
        current_user=user,
        **ctx,
    )


@dashboard_bp.route("/account")
@login_required
def my_account():
    """Render the authenticated customer's account summary."""
    user = get_current_user()
    ctx = get_dashboard_context(user)
    return render_template(
        "account.html",
        active_nav="account",
        current_user=user,
        **ctx,
    )
