"""Dashboard summary, currency formatting, and 6-month Chart.js calculations."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from flask import current_app

from services.repository import get_repository


def format_inr(paise: int) -> str:
    """Format integer paise into Indian Rupee notation (e.g. 24568000 -> '₹ 2,45,680')."""
    negative = paise < 0
    abs_paise = abs(int(paise))
    rupees, rem_paise = divmod(abs_paise, 100)

    s = str(rupees)
    if len(s) > 3:
        last_three = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = f"{','.join(groups)},{last_three}"
    else:
        formatted_int = s

    formatted = f"₹ {formatted_int}.{rem_paise:02d}" if rem_paise else f"₹ {formatted_int}"
    return f"-{formatted}" if negative else formatted


def get_user_initials(full_name: str) -> str:
    """Return up to two uppercase initials for the user avatar."""
    parts = [p for p in (full_name or "").strip().split() if p]
    if not parts:
        return "CB"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return f"{parts[0][0]}{parts[-1][0]}".upper()


def _parse_iso_datetime(value: str) -> datetime:
    cleaned = (value or "").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def _last_six_months_keys(reference: datetime | None = None) -> list[tuple[int, int, str]]:
    """Return (year, month, short_label) for the last 6 calendar months ending at reference."""
    ref = reference or datetime.now(timezone.utc)
    year = ref.year
    month = ref.month
    months: list[tuple[int, int, str]] = []
    for _ in range(6):
        label = datetime(year, month, 1, tzinfo=timezone.utc).strftime("%b")
        months.insert(0, (year, month, label))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return months


def _format_transaction_row(tx: dict[str, Any]) -> dict[str, Any]:
    tx_type = str(tx.get("tx_type", "")).upper()
    status = str(tx.get("status", "SUCCESS")).upper()
    amount_paise = int(tx.get("amount_paise", 0))
    dt = _parse_iso_datetime(tx.get("created_at", ""))

    if tx_type == "DEPOSIT":
        display_type = "Deposit"
        is_credit = True
        icon_kind = "deposit"
    elif tx_type == "WITHDRAWAL":
        display_type = "Withdrawal"
        is_credit = False
        icon_kind = "withdrawal"
    elif tx_type == "TRANSFER_IN":
        display_type = "Transfer Received"
        is_credit = True
        icon_kind = "transfer"
    else:
        display_type = "Transfer"
        is_credit = False
        icon_kind = "transfer"

    status_map = {
        "SUCCESS": ("Success", "success"),
        "FAILED": ("Failed", "failed"),
        "PENDING": ("Pending", "pending"),
    }
    status_label, status_class = status_map.get(status, (status.title(), "pending"))

    sign = "+" if is_credit else "-"
    return {
        "transaction_id": tx["transaction_id"],
        "tx_type": tx_type,
        "display_type": display_type,
        "icon_kind": icon_kind,
        "is_credit": is_credit,
        "amount_paise": amount_paise,
        "signed_amount": f"{sign}{format_inr(amount_paise).replace('₹ ', '₹')}",
        "formatted_date": dt.strftime("%b %d, %Y"),
        "status_label": status_label,
        "status_class": status_class,
        "description": tx.get("description") or "",
        "counterparty_account": tx.get("counterparty_account") or "",
    }


def get_shell_context(user: dict[str, Any]) -> dict[str, Any]:
    """Build shared navigation shell data (avatar initials, unread notifications)."""
    repo = get_repository(current_app.config)
    unread_count = repo.get_unread_notification_count(user["user_id"])
    return {
        "user_initials": get_user_initials(user.get("full_name", "")),
        "unread_notifications_count": unread_count,
    }


def get_dashboard_context(user: dict[str, Any]) -> dict[str, Any]:
    """Aggregate real balance, transaction totals, recent activity, and 6-month chart series."""
    repo = get_repository(current_app.config)
    user_id = user["user_id"]
    account = repo.get_account_by_user_id(user_id)
    transactions = repo.get_transactions_by_user(user_id)

    balance_paise = int(account["balance_paise"]) if account else 0

    deposits_paise = 0
    deposit_count = 0
    withdrawals_paise = 0
    withdrawal_count = 0
    transfers_paise = 0
    transfer_count = 0

    month_buckets = _last_six_months_keys()
    monthly_totals: dict[tuple[int, int], dict[str, int]] = {
        (yr, mo): {"deposits": 0, "withdrawals": 0, "transfers": 0, "volume": 0}
        for yr, mo, _ in month_buckets
    }

    for tx in transactions:
        status = str(tx.get("status", "SUCCESS")).upper()
        tx_type = str(tx.get("tx_type", "")).upper()
        amount = int(tx.get("amount_paise", 0))
        dt = _parse_iso_datetime(tx.get("created_at", ""))
        bucket_key = (dt.year, dt.month)

        if status == "SUCCESS":
            if tx_type == "DEPOSIT":
                deposits_paise += amount
                deposit_count += 1
                if bucket_key in monthly_totals:
                    monthly_totals[bucket_key]["deposits"] += amount
                    monthly_totals[bucket_key]["volume"] += amount
            elif tx_type == "WITHDRAWAL":
                withdrawals_paise += amount
                withdrawal_count += 1
                if bucket_key in monthly_totals:
                    monthly_totals[bucket_key]["withdrawals"] += amount
                    monthly_totals[bucket_key]["volume"] += amount
            elif tx_type in ("TRANSFER_OUT", "TRANSFER_IN"):
                transfers_paise += amount
                transfer_count += 1
                if bucket_key in monthly_totals:
                    monthly_totals[bucket_key]["transfers"] += amount
                    monthly_totals[bucket_key]["volume"] += amount

    labels = [label for _, _, label in month_buckets]
    volume_series = [
        float(Decimal(monthly_totals[(yr, mo)]["volume"]) / Decimal(100))
        for yr, mo, _ in month_buckets
    ]
    deposit_series = [
        float(Decimal(monthly_totals[(yr, mo)]["deposits"]) / Decimal(100))
        for yr, mo, _ in month_buckets
    ]
    withdrawal_series = [
        float(Decimal(monthly_totals[(yr, mo)]["withdrawals"]) / Decimal(100))
        for yr, mo, _ in month_buckets
    ]
    transfer_series = [
        float(Decimal(monthly_totals[(yr, mo)]["transfers"]) / Decimal(100))
        for yr, mo, _ in month_buckets
    ]

    recent_formatted = [_format_transaction_row(tx) for tx in transactions[:5]]

    return {
        "account": account,
        "total_balance": format_inr(balance_paise),
        "total_balance_paise": balance_paise,
        "total_deposits": format_inr(deposits_paise),
        "deposit_count": deposit_count,
        "total_withdrawals": format_inr(withdrawals_paise),
        "withdrawal_count": withdrawal_count,
        "total_transfers": format_inr(transfers_paise),
        "transfer_count": transfer_count,
        "total_transactions": len(transactions),
        "recent_transactions": recent_formatted,
        "chart_data": {
            "labels": labels,
            "volume": volume_series,
            "deposits": deposit_series,
            "withdrawals": withdrawal_series,
            "transfers": transfer_series,
            "has_activity": any(v > 0 for v in volume_series),
        },
        **get_shell_context(user),
    }
