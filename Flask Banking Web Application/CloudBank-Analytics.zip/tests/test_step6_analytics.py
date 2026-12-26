"""Tests for Step 6: Financial Analytics Dashboard, Date Filters, Rules, CSV Export, and Isolation."""

import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "step6_test.db")
    return app


def _setup_user(app_ctx, full_name, email, password="Password123"):
    c = app_ctx.test_client()
    c.post(
        "/register",
        data={
            "full_name": full_name,
            "email": email,
            "phone": "9876543210",
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=False,
    )
    c.post("/login", data={"email": email, "password": password})
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    user = repo.get_user_by_email(email)
    account = repo.get_account_by_user_id(user["user_id"])
    return c, user, account


def _extract_chart_payload(html: str) -> dict:
    match = re.search(
        r'<script id="cbAnalyticsChartData" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    assert match is not None
    return json.loads(match.group(1))


def test_analytics_empty_state(app_ctx):
    client, _user, _acc = _setup_user(app_ctx, "Empty User", "empty@example.com")

    resp = client.get("/analytics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Financial Analytics" in html
    assert "Insights into your banking activity." in html
    assert "No suspicious activity detected" in html
    assert "₹ 0" in html

    payload = _extract_chart_payload(html)
    assert payload["has_data"] is False
    assert all(v == 0.0 for v in payload["deposits"])
    assert all(v == 0.0 for v in payload["withdrawals"])
    assert all(v == 0.0 for v in payload["transfers"])


def test_analytics_calculations_date_filters_csv_and_user_isolation(app_ctx):
    client_a, user_a, acc_a = _setup_user(app_ctx, "Analytics User", "usera@example.com")
    client_b, user_b, acc_b = _setup_user(app_ctx, "Other User", "userb@example.com")

    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    now = datetime.now(timezone.utc)
    recent_ts = (now - timedelta(days=2)).isoformat()
    older_ts = (now - timedelta(days=45)).isoformat()

    # Recent transactions (within 7d & 30d & 6m)
    repo.create_transaction(
        {
            "transaction_id": "TXN-A1",
            "user_id": user_a["user_id"],
            "account_id": acc_a["account_id"],
            "tx_type": "DEPOSIT",
            "amount_paise": 1500000,  # ₹ 15,000
            "description": "Recent salary",
            "status": "SUCCESS",
            "reference_id": "REF-A1",
            "created_at": recent_ts,
        }
    )
    repo.create_transaction(
        {
            "transaction_id": "TXN-A2",
            "user_id": user_a["user_id"],
            "account_id": acc_a["account_id"],
            "tx_type": "WITHDRAWAL",
            "amount_paise": 300000,  # ₹ 3,000
            "description": "Recent ATM",
            "status": "SUCCESS",
            "reference_id": "REF-A2",
            "created_at": recent_ts,
        }
    )
    repo.create_transaction(
        {
            "transaction_id": "TXN-A3",
            "user_id": user_a["user_id"],
            "account_id": acc_a["account_id"],
            "tx_type": "TRANSFER_OUT",
            "amount_paise": 200000,  # ₹ 2,000
            "counterparty_account": acc_b["account_number"],
            "description": "Recent transfer",
            "status": "SUCCESS",
            "reference_id": "REF-A3",
            "created_at": recent_ts,
        }
    )

    # Older transaction (45 days ago -> excluded from 7d & 30d, included in 6m & 12m)
    repo.create_transaction(
        {
            "transaction_id": "TXN-A4",
            "user_id": user_a["user_id"],
            "account_id": acc_a["account_id"],
            "tx_type": "DEPOSIT",
            "amount_paise": 1000000,  # ₹ 10,000
            "description": "Older bonus",
            "status": "SUCCESS",
            "reference_id": "REF-A4",
            "created_at": older_ts,
        }
    )

    # User B confidential transaction (must NEVER leak to User A)
    repo.create_transaction(
        {
            "transaction_id": "TXN-B-PRIVATE",
            "user_id": user_b["user_id"],
            "account_id": acc_b["account_id"],
            "tx_type": "DEPOSIT",
            "amount_paise": 8888800,  # ₹ 88,888
            "description": "Private User B",
            "status": "SUCCESS",
            "reference_id": "REF-B99",
            "created_at": recent_ts,
        }
    )

    # Default 6m view includes all 4 User A transactions (Total volume = 30,000)
    html_6m = client_a.get("/analytics?period=6m").get_data(as_text=True)
    assert "₹ 30,000" in html_6m
    assert "₹ 25,000" in html_6m  # deposits
    assert "₹ 3,000" in html_6m   # withdrawals
    assert "₹ 2,000" in html_6m   # transfers
    assert "88,888" not in html_6m
    assert "TXN-B-PRIVATE" not in html_6m

    payload_6m = _extract_chart_payload(html_6m)
    assert payload_6m["granularity"] == "month"
    assert sum(payload_6m["deposits"]) == 25000.0
    assert sum(payload_6m["withdrawals"]) == 3000.0
    assert sum(payload_6m["transfers"]) == 2000.0
    assert sum(payload_6m["counts"]) == 4

    # 7d view excludes older 10,000 deposit (Total volume = 20,000)
    html_7d = client_a.get("/analytics?period=7d").get_data(as_text=True)
    assert "₹ 20,000" in html_7d
    payload_7d = _extract_chart_payload(html_7d)
    assert payload_7d["granularity"] == "day"
    assert sum(payload_7d["deposits"]) == 15000.0
    assert sum(payload_7d["counts"]) == 3

    # Custom date range covering only older transaction
    older_day = (now - timedelta(days=45)).date().isoformat()
    html_custom = client_a.get(
        f"/analytics?period=custom&date_from={older_day}&date_to={older_day}"
    ).get_data(as_text=True)
    assert "₹ 10,000" in html_custom

    # Reversed custom date range shows validation error safely
    bad_custom = client_a.get(
        "/analytics?period=custom&date_from=2026-12-31&date_to=2026-01-01"
    ).get_data(as_text=True)
    assert "From Date cannot be later than To Date" in bad_custom

    # CSV export includes summary + transactions and excludes User B
    csv_resp = client_a.get("/analytics/export?period=7d")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["Content-Type"]
    csv_text = csv_resp.get_data(as_text=True)
    assert "FINANCIAL SUMMARY" in csv_text
    assert "15000.00" in csv_text
    assert "TXN-A1" in csv_text
    assert "TXN-A4" not in csv_text
    assert "TXN-B-PRIVATE" not in csv_text


def test_suspicious_transaction_rules_detection(app_ctx):
    client, user, acc = _setup_user(app_ctx, "Rule Tester", "rules@example.com")
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    base = datetime.now(timezone.utc) - timedelta(hours=1)

    # 1. Large transaction (>= ₹50,000)
    repo.create_transaction(
        {
            "transaction_id": "TXN-LARGE",
            "user_id": user["user_id"],
            "account_id": acc["account_id"],
            "tx_type": "DEPOSIT",
            "amount_paise": 6000000,  # ₹ 60,000
            "description": "Large deposit",
            "status": "SUCCESS",
            "reference_id": "REF-LARGE",
            "created_at": (base - timedelta(days=3)).isoformat(),
        }
    )

    # 2. Rapid interval (3 transactions within 2 minutes) + repeated high-value withdrawals (>= ₹10,000)
    for i in range(3):
        repo.create_transaction(
            {
                "transaction_id": f"TXN-RAPID-{i}",
                "user_id": user["user_id"],
                "account_id": acc["account_id"],
                "tx_type": "WITHDRAWAL",
                "amount_paise": 1200000,  # ₹ 12,000
                "description": f"Rapid ATM {i}",
                "status": "SUCCESS",
                "reference_id": f"REF-RAPID-{i}",
                "created_at": (base + timedelta(seconds=i * 45)).isoformat(),
            }
        )

    # 3. High daily frequency (add 3 more small transactions on the same day -> 6 total that day)
    for i in range(3):
        repo.create_transaction(
            {
                "transaction_id": f"TXN-FREQ-{i}",
                "user_id": user["user_id"],
                "account_id": acc["account_id"],
                "tx_type": "TRANSFER_OUT",
                "amount_paise": 10000,  # ₹ 100
                "description": f"Frequent small {i}",
                "status": "SUCCESS",
                "reference_id": f"REF-FREQ-{i}",
                "created_at": (base + timedelta(minutes=20 + i * 5)).isoformat(),
            }
        )

    html = client.get("/analytics?period=30d").get_data(as_text=True)
    assert "Suspicious Activity Indicators" in html
    assert "Pending Human Review" in html
    assert "REF-LARGE" in html
    assert "High-value transaction" in html
    assert "Multiple rapid transactions" in html
    assert "Repeated high-value withdrawals" in html
    assert "Unusual daily frequency" in html
