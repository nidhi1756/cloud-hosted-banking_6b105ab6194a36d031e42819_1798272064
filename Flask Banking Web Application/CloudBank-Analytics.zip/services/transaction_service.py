"""Transaction history filtering, formatting, pagination, and CSV export."""

from __future__ import annotations

import csv
import io
import math
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from flask import current_app

from services.dashboard_service import format_inr
from services.repository import get_repository

DATE_INPUT_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_FILTERS = {"all", "deposit", "withdrawal", "transfer"}


def _parse_iso(value: str) -> datetime:
    cleaned = (value or "").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def _format_history_row(tx: dict[str, Any]) -> dict[str, Any]:
    tx_type = str(tx.get("tx_type", "")).upper()
    status = str(tx.get("status", "SUCCESS")).upper()
    amount_paise = int(tx.get("amount_paise", 0))
    dt = _parse_iso(tx.get("created_at", ""))

    if tx_type == "DEPOSIT":
        display_type = "Deposit"
        type_class = "deposit"
        amt_class = "deposit"
        sign = "+"
    elif tx_type == "WITHDRAWAL":
        display_type = "Withdrawal"
        type_class = "withdrawal"
        amt_class = "withdrawal"
        sign = "-"
    elif tx_type == "TRANSFER_IN":
        display_type = "Transfer Received"
        type_class = "transfer"
        amt_class = "transfer"
        sign = "+"
    else:
        display_type = "Transfer Sent"
        type_class = "transfer"
        amt_class = "transfer"
        sign = "-"

    status_map = {
        "SUCCESS": ("Success", "success"),
        "FAILED": ("Failed", "failed"),
        "PENDING": ("Pending", "pending"),
    }
    status_label, status_class = status_map.get(status, (status.title(), "pending"))

    return {
        "transaction_id": tx["transaction_id"],
        "reference_id": tx.get("reference_id") or "—",
        "tx_type": tx_type,
        "display_type": display_type,
        "type_class": type_class,
        "amt_class": amt_class,
        "description": tx.get("description") or display_type,
        "counterparty_account": tx.get("counterparty_account") or "—",
        "amount_paise": amount_paise,
        "amount_rupees": f"{Decimal(amount_paise) / Decimal(100):.2f}",
        "signed_amount": f"{sign}{format_inr(amount_paise).replace('₹ ', '₹')}",
        "formatted_datetime": dt.strftime("%b %d, %Y %I:%M %p UTC"),
        "iso_timestamp": tx.get("created_at", ""),
        "status_label": status_label,
        "status_class": status_class,
    }


def _normalize_filters(raw_args: dict[str, str]) -> dict[str, Any]:
    search_q = (raw_args.get("q") or "").strip()[:80]
    tx_filter = (raw_args.get("type") or "all").strip().lower()
    if tx_filter not in VALID_FILTERS:
        tx_filter = "all"

    date_from = (raw_args.get("date_from") or "").strip()
    if not DATE_INPUT_REGEX.match(date_from):
        date_from = ""

    date_to = (raw_args.get("date_to") or "").strip()
    if not DATE_INPUT_REGEX.match(date_to):
        date_to = ""

    sort_dir = "asc" if (raw_args.get("sort") or "desc").strip().lower() == "asc" else "desc"

    try:
        page = max(1, int(raw_args.get("page", "1")))
    except ValueError:
        page = 1

    return {
        "q": search_q,
        "type": tx_filter,
        "date_from": date_from,
        "date_to": date_to,
        "sort": sort_dir,
        "page": page,
    }


def get_paginated_history(
    user_id: str, raw_args: dict[str, str], per_page: int = 10
) -> dict[str, Any]:
    """Query filtered, sorted, and paginated transactions for the logged-in user."""
    filters = _normalize_filters(raw_args)
    repo = get_repository(current_app.config)

    rows, total_count = repo.query_transactions_by_user(
        user_id=user_id,
        search_q=filters["q"],
        tx_filter=filters["type"],
        date_from=filters["date_from"],
        date_to=filters["date_to"],
        sort_dir=filters["sort"],
        page=filters["page"],
        per_page=per_page,
    )

    total_pages = max(1, math.ceil(total_count / per_page)) if total_count else 1
    current_page = min(filters["page"], total_pages)
    if current_page != filters["page"]:
        rows, total_count = repo.query_transactions_by_user(
            user_id=user_id,
            search_q=filters["q"],
            tx_filter=filters["type"],
            date_from=filters["date_from"],
            date_to=filters["date_to"],
            sort_dir=filters["sort"],
            page=current_page,
            per_page=per_page,
        )

    filters["page"] = current_page
    formatted_rows = [_format_history_row(tx) for tx in rows]
    has_filters = bool(
        filters["q"]
        or filters["type"] != "all"
        or filters["date_from"]
        or filters["date_to"]
    )

    return {
        "transactions": formatted_rows,
        "filters": filters,
        "has_filters": has_filters,
        "total_count": total_count,
        "current_page": current_page,
        "total_pages": total_pages,
        "per_page": per_page,
    }


def _csv_safe_cell(value: str) -> str:
    """Neutralize spreadsheet formula prefixes in user-controlled CSV cells."""
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


def build_transactions_csv(user_id: str, raw_args: dict[str, str]) -> str:
    """Generate a CSV string of all transactions matching the active user filters."""
    filters = _normalize_filters(raw_args)
    repo = get_repository(current_app.config)
    rows, _ = repo.query_transactions_by_user(
        user_id=user_id,
        search_q=filters["q"],
        tx_filter=filters["type"],
        date_from=filters["date_from"],
        date_to=filters["date_to"],
        sort_dir=filters["sort"],
        page=1,
        per_page=None,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Transaction ID",
            "Reference ID",
            "Date and Time (UTC)",
            "Transaction Type",
            "Description",
            "Counterparty Account",
            "Amount (INR)",
            "Status",
        ]
    )

    for tx in rows:
        item = _format_history_row(tx)
        writer.writerow(
            [
                item["transaction_id"],
                item["reference_id"],
                item["formatted_datetime"],
                item["display_type"],
                _csv_safe_cell(item["description"]),
                item["counterparty_account"],
                item["amount_rupees"],
                item["status_label"],
            ]
        )

    return output.getvalue()
