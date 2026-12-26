"""Server-side financial analytics, trend aggregation, suspicious rules, and CSV export."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from flask import current_app

from services.dashboard_service import format_inr, get_shell_context
from services.repository import get_repository

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

VALID_PERIODS = {
    "7d": "Last 7 Days",
    "30d": "Last 30 Days",
    "6m": "Last 6 Months",
    "12m": "Last 12 Months",
    "custom": "Custom Range",
}

# Rule-based indicator thresholds (paise)
LARGE_TX_THRESHOLD_PAISE = 5_000_000  # ₹ 50,000
HIGH_VALUE_WITHDRAWAL_PAISE = 1_000_000  # ₹ 10,000
OUTLIER_FLOOR_PAISE = 1_000_000  # ₹ 10,000
RAPID_INTERVAL_SECONDS = 300  # 5 minutes
RAPID_TX_COUNT = 3
DAILY_FREQUENCY_THRESHOLD = 6


def _parse_iso(value: str) -> datetime:
    cleaned = (value or "").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def _subtract_months(ref_date: date, months_back: int) -> date:
    """Return the first day of the month (months_back - 1) prior to ref_date."""
    year = ref_date.year
    month = ref_date.month - (months_back - 1)
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1)


def resolve_date_range(
    raw_period: str | None,
    raw_from: str | None,
    raw_to: str | None,
    today: date | None = None,
) -> dict[str, Any]:
    """Validate and resolve the requested reporting window."""
    ref_today = today or datetime.now(timezone.utc).date()
    period = (raw_period or "6m").strip().lower()
    if period not in VALID_PERIODS:
        period = "6m"

    error_msg: str | None = None
    start_date: date
    end_date: date = ref_today

    if period == "custom":
        from_str = (raw_from or "").strip()
        to_str = (raw_to or "").strip()
        if not DATE_RE.match(from_str) or not DATE_RE.match(to_str):
            error_msg = "Please provide valid From and To dates (YYYY-MM-DD). Showing Last 6 Months."
            period = "6m"
        else:
            try:
                parsed_from = date.fromisoformat(from_str)
                parsed_to = date.fromisoformat(to_str)
                if parsed_from > parsed_to:
                    error_msg = "From Date cannot be later than To Date. Showing Last 6 Months."
                    period = "6m"
                else:
                    start_date = parsed_from
                    end_date = parsed_to
            except ValueError:
                error_msg = "Invalid calendar date selected. Showing Last 6 Months."
                period = "6m"

    if period == "7d":
        start_date = ref_today - timedelta(days=6)
        end_date = ref_today
    elif period == "30d":
        start_date = ref_today - timedelta(days=29)
        end_date = ref_today
    elif period == "6m":
        start_date = _subtract_months(ref_today, 6)
        end_date = ref_today
    elif period == "12m":
        start_date = _subtract_months(ref_today, 12)
        end_date = ref_today

    return {
        "period": period,
        "period_label": VALID_PERIODS[period],
        "start_date": start_date,
        "end_date": end_date,
        "date_from": start_date.isoformat(),
        "date_to": end_date.isoformat(),
        "range_error": error_msg,
    }


def _generate_buckets(start_date: date, end_date: date) -> tuple[str, list[tuple[str, str]]]:
    """Build chronological chart buckets: daily for <= 35 days, monthly otherwise."""
    span_days = (end_date - start_date).days + 1
    if span_days <= 35:
        buckets: list[tuple[str, str]] = []
        cursor = start_date
        while cursor <= end_date:
            buckets.append((cursor.isoformat(), cursor.strftime("%b %d")))
            cursor += timedelta(days=1)
        return "day", buckets

    buckets = []
    yr, mo = start_date.year, start_date.month
    while (yr, mo) <= (end_date.year, end_date.month):
        key = f"{yr:04d}-{mo:02d}"
        label = date(yr, mo, 1).strftime("%b %y") if (end_date.year != start_date.year) else date(yr, mo, 1).strftime("%b")
        buckets.append((key, label))
        mo += 1
        if mo > 12:
            mo = 1
            yr += 1
    return "month", buckets


def _display_tx_type(tx_type: str) -> str:
    return {
        "DEPOSIT": "Deposit",
        "WITHDRAWAL": "Withdrawal",
        "TRANSFER_OUT": "Transfer Sent",
        "TRANSFER_IN": "Transfer Received",
    }.get(tx_type, tx_type.title())


def detect_suspicious_transactions(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rule-based indicator detector for human review (not confirmed fraud)."""
    if not transactions:
        return []

    parsed: list[tuple[dict[str, Any], datetime]] = sorted(
        [(tx, _parse_iso(tx.get("created_at", ""))) for tx in transactions],
        key=lambda item: item[1],
    )
    reasons_by_id: dict[str, list[str]] = defaultdict(list)

    amounts = [int(tx.get("amount_paise", 0)) for tx, _ in parsed if int(tx.get("amount_paise", 0)) > 0]
    avg_amount = (sum(amounts) / len(amounts)) if len(amounts) >= 3 else 0

    # Rule 1: Unusually large single transaction
    for tx, _dt in parsed:
        amt = int(tx.get("amount_paise", 0))
        tx_id = tx["transaction_id"]
        if amt >= LARGE_TX_THRESHOLD_PAISE:
            reasons_by_id[tx_id].append(
                f"High-value transaction (≥ {format_inr(LARGE_TX_THRESHOLD_PAISE)})"
            )
        elif avg_amount > 0 and amt >= OUTLIER_FLOOR_PAISE and amt > (avg_amount * 3):
            reasons_by_id[tx_id].append(
                "Significantly above customer's historical average (> 3x average)"
            )

    # Rule 2: Rapid transactions within a short interval (5 minutes)
    n = len(parsed)
    for i in range(n):
        window_group = [parsed[i]]
        t_start = parsed[i][1]
        for j in range(i + 1, n):
            if (parsed[j][1] - t_start).total_seconds() <= RAPID_INTERVAL_SECONDS:
                window_group.append(parsed[j])
            else:
                break
        if len(window_group) >= RAPID_TX_COUNT:
            for tx, _ in window_group:
                reasons_by_id[tx["transaction_id"]].append(
                    f"Multiple rapid transactions ({len(window_group)} within 5 minutes)"
                )

    # Rule 3: Repeated high-value withdrawals within 24 hours
    withdrawals = [
        (tx, dt)
        for tx, dt in parsed
        if str(tx.get("tx_type", "")).upper() == "WITHDRAWAL"
        and int(tx.get("amount_paise", 0)) >= HIGH_VALUE_WITHDRAWAL_PAISE
    ]
    for i in range(len(withdrawals)):
        w_group = [withdrawals[i]]
        t_start = withdrawals[i][1]
        for j in range(i + 1, len(withdrawals)):
            if (withdrawals[j][1] - t_start).total_seconds() <= 86400:
                w_group.append(withdrawals[j])
            else:
                break
        if len(w_group) >= 2:
            for tx, _ in w_group:
                reasons_by_id[tx["transaction_id"]].append(
                    f"Repeated high-value withdrawals (≥ {format_inr(HIGH_VALUE_WITHDRAWAL_PAISE)} within 24h)"
                )

    # Rule 4: Unusual daily transaction frequency
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tx, dt in parsed:
        by_day[dt.date().isoformat()].append(tx)
    for _day, day_txs in by_day.items():
        if len(day_txs) >= DAILY_FREQUENCY_THRESHOLD:
            for tx in day_txs:
                reasons_by_id[tx["transaction_id"]].append(
                    f"Unusual daily frequency ({len(day_txs)} transactions in one day)"
                )

    alerts: list[dict[str, Any]] = []
    # Return newest flagged alerts first
    for tx, dt in reversed(parsed):
        tx_id = tx["transaction_id"]
        if tx_id not in reasons_by_id:
            continue
        # Preserve insertion order while deduplicating reasons
        unique_reasons = list(dict.fromkeys(reasons_by_id[tx_id]))
        alerts.append(
            {
                "transaction_id": tx_id,
                "reference_id": tx.get("reference_id") or tx_id,
                "display_type": _display_tx_type(str(tx.get("tx_type", "")).upper()),
                "amount_paise": int(tx.get("amount_paise", 0)),
                "amount_formatted": format_inr(int(tx.get("amount_paise", 0))),
                "formatted_datetime": dt.strftime("%b %d, %Y %I:%M %p UTC"),
                "reason": "; ".join(unique_reasons),
                "review_status": "Pending Human Review",
            }
        )
    return alerts


def get_analytics_context(
    user: dict[str, Any], raw_args: dict[str, str], today: date | None = None
) -> dict[str, Any]:
    """Compute complete financial analytics from the logged-in user's real DB records."""
    range_info = resolve_date_range(
        raw_args.get("period"),
        raw_args.get("date_from"),
        raw_args.get("date_to"),
        today=today,
    )

    repo = get_repository(current_app.config)
    all_txs = repo.get_transactions_by_user(user["user_id"])

    start_d = range_info["start_date"]
    end_d = range_info["end_date"]

    filtered_txs: list[dict[str, Any]] = []
    for tx in all_txs:
        tx_date = _parse_iso(tx.get("created_at", "")).date()
        if start_d <= tx_date <= end_d:
            filtered_txs.append(tx)

    granularity, buckets = _generate_buckets(start_d, end_d)
    bucket_data: dict[str, dict[str, int]] = {
        key: {"deposits": 0, "withdrawals": 0, "transfers": 0, "count": 0}
        for key, _label in buckets
    }

    deposits_paise = 0
    withdrawals_paise = 0
    transfers_out_paise = 0
    transfers_in_paise = 0

    for tx in filtered_txs:
        status = str(tx.get("status", "SUCCESS")).upper()
        if status != "SUCCESS":
            continue
        tx_type = str(tx.get("tx_type", "")).upper()
        amount = int(tx.get("amount_paise", 0))
        dt = _parse_iso(tx.get("created_at", ""))
        b_key = dt.date().isoformat() if granularity == "day" else dt.strftime("%Y-%m")

        if b_key in bucket_data:
            bucket_data[b_key]["count"] += 1

        if tx_type == "DEPOSIT":
            deposits_paise += amount
            if b_key in bucket_data:
                bucket_data[b_key]["deposits"] += amount
        elif tx_type == "WITHDRAWAL":
            withdrawals_paise += amount
            if b_key in bucket_data:
                bucket_data[b_key]["withdrawals"] += amount
        elif tx_type == "TRANSFER_OUT":
            transfers_out_paise += amount
            if b_key in bucket_data:
                bucket_data[b_key]["transfers"] += amount
        elif tx_type == "TRANSFER_IN":
            transfers_in_paise += amount
            if b_key in bucket_data:
                bucket_data[b_key]["transfers"] += amount

    transfers_paise = transfers_out_paise + transfers_in_paise
    total_volume_paise = deposits_paise + withdrawals_paise + transfers_paise

    def _pct(part: int, whole: int) -> float:
        if whole <= 0:
            return 0.0
        return round((part / whole) * 100, 1)

    labels = [label for _key, label in buckets]
    deposits_series = [
        float(Decimal(bucket_data[key]["deposits"]) / Decimal(100)) for key, _ in buckets
    ]
    withdrawals_series = [
        float(Decimal(bucket_data[key]["withdrawals"]) / Decimal(100)) for key, _ in buckets
    ]
    transfers_series = [
        float(Decimal(bucket_data[key]["transfers"]) / Decimal(100)) for key, _ in buckets
    ]
    counts_series = [bucket_data[key]["count"] for key, _ in buckets]

    breakdown = [
        {
            "key": "deposits",
            "label": "Deposits (Inflow)",
            "amount_paise": deposits_paise,
            "amount_rupees": float(Decimal(deposits_paise) / Decimal(100)),
            "amount_formatted": format_inr(deposits_paise),
            "percentage": _pct(deposits_paise, total_volume_paise),
            "color": "#16A36A",
        },
        {
            "key": "withdrawals",
            "label": "Withdrawals (Spending)",
            "amount_paise": withdrawals_paise,
            "amount_rupees": float(Decimal(withdrawals_paise) / Decimal(100)),
            "amount_formatted": format_inr(withdrawals_paise),
            "percentage": _pct(withdrawals_paise, total_volume_paise),
            "color": "#E11D48",
        },
        {
            "key": "transfers",
            "label": "Transfers (Sent + Received)",
            "amount_paise": transfers_paise,
            "amount_rupees": float(Decimal(transfers_paise) / Decimal(100)),
            "amount_formatted": format_inr(transfers_paise),
            "percentage": _pct(transfers_paise, total_volume_paise),
            "color": "#1769E0",
        },
    ]

    suspicious_alerts = detect_suspicious_transactions(filtered_txs)

    return {
        "range_info": range_info,
        "valid_periods": VALID_PERIODS,
        "summary": {
            "total_volume": format_inr(total_volume_paise),
            "total_volume_paise": total_volume_paise,
            "total_deposits": format_inr(deposits_paise),
            "total_deposits_paise": deposits_paise,
            "total_withdrawals": format_inr(withdrawals_paise),
            "total_withdrawals_paise": withdrawals_paise,
            "total_transfers": format_inr(transfers_paise),
            "total_transfers_paise": transfers_paise,
            "transfers_sent": format_inr(transfers_out_paise),
            "transfers_received": format_inr(transfers_in_paise),
            "transaction_count": len(filtered_txs),
            "inflow_total": format_inr(deposits_paise + transfers_in_paise),
            "outflow_total": format_inr(withdrawals_paise + transfers_out_paise),
        },
        "breakdown": breakdown,
        "suspicious_alerts": suspicious_alerts,
        "filtered_transactions": filtered_txs,
        "chart_payload": {
            "granularity": granularity,
            "labels": labels,
            "deposits": deposits_series,
            "withdrawals": withdrawals_series,
            "transfers": transfers_series,
            "counts": counts_series,
            "breakdown_labels": [b["label"] for b in breakdown],
            "breakdown_values": [b["amount_rupees"] for b in breakdown],
            "breakdown_colors": [b["color"] for b in breakdown],
            "has_data": total_volume_paise > 0,
        },
        **get_shell_context(user),
    }


def _csv_safe(value: str) -> str:
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


def build_analytics_csv(user: dict[str, Any], raw_args: dict[str, str]) -> str:
    """Build a downloadable CSV containing analytics summary, period breakdown, alerts, and transactions."""
    ctx = get_analytics_context(user, raw_args)
    summary = ctx["summary"]
    range_info = ctx["range_info"]
    chart = ctx["chart_payload"]

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(["CloudBank Analytics - Financial Analytics Report"])
    writer.writerow(["Customer", _csv_safe(user.get("full_name", ""))])
    writer.writerow(["Account Number", user.get("account_number", "")])
    writer.writerow(["Reporting Period", f"{range_info['period_label']} ({range_info['date_from']} to {range_info['date_to']})"])
    writer.writerow([])

    writer.writerow(["FINANCIAL SUMMARY"])
    writer.writerow(["Metric", "Amount (INR)"])
    writer.writerow(["Total Transaction Volume", f"{Decimal(summary['total_volume_paise']) / Decimal(100):.2f}"])
    writer.writerow(["Total Deposits (Money Received)", f"{Decimal(summary['total_deposits_paise']) / Decimal(100):.2f}"])
    writer.writerow(["Total Withdrawals (Spending Outflow)", f"{Decimal(summary['total_withdrawals_paise']) / Decimal(100):.2f}"])
    writer.writerow(["Total Transfers (Sent + Received)", f"{Decimal(summary['total_transfers_paise']) / Decimal(100):.2f}"])
    writer.writerow(["Total Transactions", summary["transaction_count"]])
    writer.writerow([])

    writer.writerow(["PERIOD BREAKDOWN"])
    writer.writerow(["Period", "Deposits (INR)", "Withdrawals (INR)", "Transfers (INR)", "Transaction Count"])
    for idx, label in enumerate(chart["labels"]):
        writer.writerow(
            [
                label,
                f"{chart['deposits'][idx]:.2f}",
                f"{chart['withdrawals'][idx]:.2f}",
                f"{chart['transfers'][idx]:.2f}",
                chart["counts"][idx],
            ]
        )
    writer.writerow([])

    writer.writerow(["SUSPICIOUS ACTIVITY INDICATORS (FOR HUMAN REVIEW ONLY)"])
    writer.writerow(["Transaction ID", "Reference ID", "Type", "Amount (INR)", "Detection Reason", "Review Status"])
    for alert in ctx["suspicious_alerts"]:
        writer.writerow(
            [
                alert["transaction_id"],
                alert["reference_id"],
                alert["display_type"],
                f"{Decimal(alert['amount_paise']) / Decimal(100):.2f}",
                _csv_safe(alert["reason"]),
                alert["review_status"],
            ]
        )
    writer.writerow([])

    writer.writerow(["TRANSACTIONS IN PERIOD"])
    writer.writerow(["Transaction ID", "Reference ID", "Date & Time (UTC)", "Type", "Description", "Amount (INR)", "Status"])
    for tx in ctx["filtered_transactions"]:
        writer.writerow(
            [
                tx["transaction_id"],
                tx.get("reference_id") or "",
                tx.get("created_at") or "",
                _display_tx_type(str(tx.get("tx_type", "")).upper()),
                _csv_safe(tx.get("description") or ""),
                f"{Decimal(int(tx.get('amount_paise', 0))) / Decimal(100):.2f}",
                tx.get("status") or "SUCCESS",
            ]
        )

    return output.getvalue()
