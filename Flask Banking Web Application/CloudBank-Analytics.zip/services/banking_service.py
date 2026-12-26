"""Banking business logic for deposits, withdrawals, and money transfers."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from flask import current_app

from services.dashboard_service import format_inr
from services.repository import (
    AccountNotFoundError,
    DuplicateTransactionError,
    InsufficientBalanceError,
    InvalidTransferError,
    get_repository,
)

MAX_TRANSACTION_RUPEES = Decimal("10000000.00")


def parse_amount_to_paise(raw_amount: str) -> int:
    """Parse and validate a positive INR amount string into exact integer paise."""
    cleaned = (raw_amount or "").strip().replace(",", "")
    if not cleaned:
        raise ValueError("Please enter an amount.")

    try:
        amount = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("Please enter a valid numeric amount.") from exc

    if not amount.is_finite():
        raise ValueError("Please enter a valid finite amount.")

    if amount <= Decimal("0"):
        raise ValueError("Amount must be greater than zero.")

    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Amount cannot have more than 2 decimal places.")

    if amount > MAX_TRANSACTION_RUPEES:
        raise ValueError("Amount exceeds the single-transaction limit of ₹ 1,00,00,000.")

    return int((amount * 100).to_integral_exact())


def clean_description(raw_description: str | None, default_text: str) -> str:
    """Sanitize and bound optional transaction remarks."""
    text = " ".join((raw_description or "").split())
    if not text:
        return default_text
    return text[:140]


def process_deposit(
    user_id: str,
    raw_amount: str,
    raw_description: str | None,
    idempotency_key: str | None = None,
) -> tuple[dict[str, Any] | None, str | None, int]:
    """Validate and execute a customer deposit.

    Returns (receipt_dict, error_message, http_status).
    """
    try:
        amount_paise = parse_amount_to_paise(raw_amount)
    except ValueError as exc:
        return None, str(exc), 400

    description = clean_description(raw_description, "Account Deposit")
    repo = get_repository(current_app.config)

    try:
        updated_account, tx = repo.execute_deposit(
            user_id=user_id,
            amount_paise=amount_paise,
            description=description,
            idempotency_key=idempotency_key,
        )
    except DuplicateTransactionError as exc:
        return None, str(exc), 409
    except AccountNotFoundError as exc:
        return None, str(exc), 404

    receipt = {
        "transaction_id": tx["transaction_id"],
        "reference_id": tx["reference_id"],
        "amount_formatted": format_inr(amount_paise),
        "updated_balance": format_inr(int(updated_account["balance_paise"])),
        "description": tx["description"],
        "status": tx["status"],
    }
    return receipt, None, 200


def lookup_recipient_account(
    sender_account_number: str, raw_recipient_account: str
) -> tuple[dict[str, str] | None, str | None]:
    """Validate and return safe recipient summary (account_number, owner_name) if valid."""
    cleaned = (raw_recipient_account or "").strip().upper()
    if not cleaned or len(cleaned) < 6 or not cleaned.isalnum():
        return None, "Please enter a valid recipient account number."

    if cleaned == (sender_account_number or "").strip().upper():
        return None, "Cannot transfer to your own account."

    repo = get_repository(current_app.config)
    recipient = repo.get_account_by_number(cleaned)
    if not recipient:
        return None, "Recipient account not found."

    return {
        "account_number": recipient["account_number"],
        "owner_name": recipient["owner_name"],
        "status": recipient.get("status", "ACTIVE"),
    }, None


def process_transfer(
    sender_user_id: str,
    raw_recipient_account: str,
    raw_amount: str,
    raw_description: str | None,
    idempotency_key: str | None = None,
) -> tuple[dict[str, Any] | None, str | None, int]:
    """Validate and atomically execute a transfer from sender to recipient."""
    recipient_acc = (raw_recipient_account or "").strip().upper()
    if not recipient_acc or len(recipient_acc) < 6 or not recipient_acc.isalnum():
        return None, "Please enter a valid recipient account number.", 400

    try:
        amount_paise = parse_amount_to_paise(raw_amount)
    except ValueError as exc:
        return None, str(exc), 400

    description = clean_description(raw_description, f"Transfer to {recipient_acc}")
    repo = get_repository(current_app.config)

    try:
        updated_sender, tx, recipient_info = repo.execute_transfer(
            sender_user_id=sender_user_id,
            recipient_account_number=recipient_acc,
            amount_paise=amount_paise,
            description=description,
            idempotency_key=idempotency_key,
        )
    except DuplicateTransactionError as exc:
        return None, str(exc), 409
    except InvalidTransferError as exc:
        return None, str(exc), 400
    except InsufficientBalanceError as exc:
        return None, str(exc), 400
    except AccountNotFoundError as exc:
        return None, str(exc), 404

    receipt = {
        "transaction_id": tx["transaction_id"],
        "reference_id": tx["reference_id"],
        "amount_formatted": format_inr(amount_paise),
        "updated_balance": format_inr(int(updated_sender["balance_paise"])),
        "recipient_account": recipient_info["account_number"],
        "recipient_name": recipient_info["owner_name"],
        "description": tx["description"],
        "status": tx["status"],
    }
    return receipt, None, 200


def process_withdrawal(
    user_id: str,
    raw_amount: str,
    raw_description: str | None,
    idempotency_key: str | None = None,
) -> tuple[dict[str, Any] | None, str | None, int]:
    """Validate and execute a customer withdrawal.

    Returns (receipt_dict, error_message, http_status).
    """
    try:
        amount_paise = parse_amount_to_paise(raw_amount)
    except ValueError as exc:
        return None, str(exc), 400

    description = clean_description(raw_description, "Account Withdrawal")
    repo = get_repository(current_app.config)

    try:
        updated_account, tx = repo.execute_withdrawal(
            user_id=user_id,
            amount_paise=amount_paise,
            description=description,
            idempotency_key=idempotency_key,
        )
    except DuplicateTransactionError as exc:
        return None, str(exc), 409
    except InsufficientBalanceError as exc:
        return None, str(exc), 400
    except AccountNotFoundError as exc:
        return None, str(exc), 404

    receipt = {
        "transaction_id": tx["transaction_id"],
        "reference_id": tx["reference_id"],
        "amount_formatted": format_inr(amount_paise),
        "updated_balance": format_inr(int(updated_account["balance_paise"])),
        "description": tx["description"],
        "status": tx["status"],
    }
    return receipt, None, 200


def lookup_recipient_account(
    sender_account_number: str, raw_recipient_account: str
) -> tuple[dict[str, str] | None, str | None]:
    """Validate and return safe recipient summary (account_number, owner_name) if valid."""
    cleaned = (raw_recipient_account or "").strip().upper()
    if not cleaned or len(cleaned) < 6 or not cleaned.isalnum():
        return None, "Please enter a valid recipient account number."

    if cleaned == (sender_account_number or "").strip().upper():
        return None, "Cannot transfer to your own account."

    repo = get_repository(current_app.config)
    recipient = repo.get_account_by_number(cleaned)
    if not recipient:
        return None, "Recipient account not found."

    return {
        "account_number": recipient["account_number"],
        "owner_name": recipient["owner_name"],
        "status": recipient.get("status", "ACTIVE"),
    }, None


def process_transfer(
    sender_user_id: str,
    raw_recipient_account: str,
    raw_amount: str,
    raw_description: str | None,
    idempotency_key: str | None = None,
) -> tuple[dict[str, Any] | None, str | None, int]:
    """Validate and atomically execute a transfer from sender to recipient."""
    recipient_acc = (raw_recipient_account or "").strip().upper()
    if not recipient_acc or len(recipient_acc) < 6 or not recipient_acc.isalnum():
        return None, "Please enter a valid recipient account number.", 400

    try:
        amount_paise = parse_amount_to_paise(raw_amount)
    except ValueError as exc:
        return None, str(exc), 400

    description = clean_description(raw_description, f"Transfer to {recipient_acc}")
    repo = get_repository(current_app.config)

    try:
        updated_sender, tx, recipient_info = repo.execute_transfer(
            sender_user_id=sender_user_id,
            recipient_account_number=recipient_acc,
            amount_paise=amount_paise,
            description=description,
            idempotency_key=idempotency_key,
        )
    except DuplicateTransactionError as exc:
        return None, str(exc), 409
    except InvalidTransferError as exc:
        return None, str(exc), 400
    except InsufficientBalanceError as exc:
        return None, str(exc), 400
    except AccountNotFoundError as exc:
        return None, str(exc), 404

    receipt = {
        "transaction_id": tx["transaction_id"],
        "reference_id": tx["reference_id"],
        "amount_formatted": format_inr(amount_paise),
        "updated_balance": format_inr(int(updated_sender["balance_paise"])),
        "recipient_account": recipient_info["account_number"],
        "recipient_name": recipient_info["owner_name"],
        "description": tx["description"],
        "status": tx["status"],
    }
    return receipt, None, 200
