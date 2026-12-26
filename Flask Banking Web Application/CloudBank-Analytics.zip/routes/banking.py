"""Deposit, withdrawal, and transfer routes."""

import secrets

from flask import Blueprint, g, jsonify, render_template, request

from services.auth_service import get_current_user, login_required
from services.banking_service import (
    lookup_recipient_account,
    process_deposit,
    process_transfer,
    process_withdrawal,
)
from services.dashboard_service import format_inr, get_shell_context

banking_bp = Blueprint("banking", __name__)


def _new_idempotency_key() -> str:
    return secrets.token_urlsafe(24)


def _refresh_current_user():
    if hasattr(g, "_current_user"):
        delattr(g, "_current_user")
    return get_current_user()


@banking_bp.route("/deposit", methods=["GET", "POST"])
@login_required
def deposit():
    """Handle customer money deposits with validation and duplicate protection."""
    user = get_current_user()
    receipt = None
    error = None
    amount_input = ""
    description_input = ""
    status_code = 200

    if request.method == "POST":
        amount_input = request.form.get("amount", "")
        description_input = request.form.get("description", "")
        idem_key = (request.form.get("idempotency_key") or "").strip() or None

        receipt, error, status_code = process_deposit(
            user_id=user["user_id"],
            raw_amount=amount_input,
            raw_description=description_input,
            idempotency_key=idem_key,
        )
        if receipt:
            user = _refresh_current_user()
            amount_input = ""
            description_input = ""

    return (
        render_template(
            "deposit.html",
            active_nav="deposit",
            current_user=user,
            available_balance=format_inr(user["balance_paise"]),
            receipt=receipt,
            error=error,
            amount_input=amount_input,
            description_input=description_input,
            idempotency_key=_new_idempotency_key(),
            **get_shell_context(user),
        ),
        status_code,
    )


@banking_bp.route("/withdraw", methods=["GET", "POST"])
@login_required
def withdraw():
    """Handle customer money withdrawals with balance checks and duplicate protection."""
    user = get_current_user()
    receipt = None
    error = None
    amount_input = ""
    description_input = ""
    status_code = 200

    if request.method == "POST":
        amount_input = request.form.get("amount", "")
        description_input = request.form.get("description", "")
        idem_key = (request.form.get("idempotency_key") or "").strip() or None

        receipt, error, status_code = process_withdrawal(
            user_id=user["user_id"],
            raw_amount=amount_input,
            raw_description=description_input,
            idempotency_key=idem_key,
        )
        if receipt:
            user = _refresh_current_user()
            amount_input = ""
            description_input = ""

    return (
        render_template(
            "withdraw.html",
            active_nav="withdraw",
            current_user=user,
            available_balance=format_inr(user["balance_paise"]),
            receipt=receipt,
            error=error,
            amount_input=amount_input,
            description_input=description_input,
            idempotency_key=_new_idempotency_key(),
            **get_shell_context(user),
        ),
        status_code,
    )


@banking_bp.route("/transfer", methods=["GET", "POST"])
@login_required
def transfer():
    """Handle atomic inter-account money transfers."""
    user = get_current_user()
    receipt = None
    error = None
    recipient_input = ""
    amount_input = ""
    description_input = ""
    recipient_preview = None
    status_code = 200

    if request.method == "POST":
        recipient_input = request.form.get("recipient_account", "")
        amount_input = request.form.get("amount", "")
        description_input = request.form.get("description", "")
        idem_key = (request.form.get("idempotency_key") or "").strip() or None

        receipt, error, status_code = process_transfer(
            sender_user_id=user["user_id"],
            raw_recipient_account=recipient_input,
            raw_amount=amount_input,
            raw_description=description_input,
            idempotency_key=idem_key,
        )
        if receipt:
            user = _refresh_current_user()
            recipient_input = ""
            amount_input = ""
            description_input = ""
        elif recipient_input:
            recipient_preview, _ = lookup_recipient_account(
                user["account_number"], recipient_input
            )

    return (
        render_template(
            "transfer.html",
            active_nav="transfer",
            current_user=user,
            available_balance=format_inr(user["balance_paise"]),
            receipt=receipt,
            error=error,
            recipient_input=recipient_input,
            amount_input=amount_input,
            description_input=description_input,
            recipient_preview=recipient_preview,
            idempotency_key=_new_idempotency_key(),
            **get_shell_context(user),
        ),
        status_code,
    )


@banking_bp.route("/api/recipient-lookup", methods=["GET"])
@login_required
def recipient_lookup():
    """Validate recipient account number and return safe public display details."""
    user = get_current_user()
    account_number = request.args.get("account_number", "")
    recipient, error = lookup_recipient_account(user["account_number"], account_number)
    if error or not recipient:
        return jsonify({"found": False, "error": error}), 404
    return jsonify({"found": True, "recipient": recipient}), 200
