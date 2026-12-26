"""Financial analytics dashboard and CSV report export routes."""

from flask import Blueprint, Response, render_template, request

from services.analytics_service import build_analytics_csv, get_analytics_context
from services.auth_service import get_current_user, login_required

analytics_bp = Blueprint("analytics", __name__)


@analytics_bp.route("/analytics")
@login_required
def insights():
    """Render the interactive Financial Analytics dashboard."""
    user = get_current_user()
    ctx = get_analytics_context(user, request.args)
    return render_template(
        "analytics.html",
        active_nav="analytics",
        current_user=user,
        **ctx,
    )


@analytics_bp.route("/analytics/export")
@login_required
def export_report():
    """Download the authenticated customer's financial analytics CSV report."""
    user = get_current_user()
    csv_text = build_analytics_csv(user, request.args)
    filename = f"cloudbank_analytics_{user['account_number']}.csv"
    return Response(
        csv_text,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
