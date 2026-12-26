"""Transaction history and CSV export routes."""

from flask import Blueprint, Response, render_template, request

from services.auth_service import get_current_user, login_required
from services.dashboard_service import get_shell_context
from services.transaction_service import build_transactions_csv, get_paginated_history

transactions_bp = Blueprint("transactions", __name__)


@transactions_bp.route("/transactions")
@login_required
def history():
    """Render filtered, searchable, paginated transaction history for the current customer."""
    user = get_current_user()
    history_ctx = get_paginated_history(user["user_id"], request.args, per_page=10)
    return render_template(
        "transactions.html",
        active_nav="transactions",
        current_user=user,
        **history_ctx,
        **get_shell_context(user),
    )


@transactions_bp.route("/transactions/export")
@login_required
def export_csv():
    """Export the logged-in customer's filtered transactions as a downloadable CSV."""
    user = get_current_user()
    csv_data = build_transactions_csv(user["user_id"], request.args)
    filename = f"cloudbank_transactions_{user['account_number']}.csv"
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
