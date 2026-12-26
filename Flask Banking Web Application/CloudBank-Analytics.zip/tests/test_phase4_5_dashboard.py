"""Tests for Phase 4-5: actual customer banking dashboard, charts, sidebar, and isolation."""

import json
import re
from datetime import datetime, timezone

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "dash_test.db")
    return app


@pytest.fixture()
def client(app_ctx):
    return app_ctx.test_client()


def _register_and_login(client, full_name="Aarav Mehta", email="aarav@example.com", password="Password123"):
    client.post(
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
    resp = client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/dashboard")


def test_dashboard_empty_state_uses_real_zero_data(client):
    _register_and_login(client, full_name="Aarav Mehta", email="aarav@example.com")

    resp = client.get("/dashboard")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Actual customer name & real zero balance (never hardcoded sample 2,45,680)
    assert "Welcome back, Aarav Mehta!" in html
    assert "Hello, Aarav Mehta" in html
    assert "₹ 0" in html
    assert "2,45,680" not in html
    assert "No transactions yet" in html
    assert "No transactions recorded yet" in html
    assert "cbMonthlyTransactionsChart" in html

    # Sidebar items present
    for label in (
        "Dashboard",
        "My Account",
        "Deposit",
        "Withdraw",
        "Transfer",
        "Transactions",
        "Analytics",
        "Notifications",
        "Profile",
        "Logout",
    ):
        assert label in html


def test_dashboard_displays_real_transactions_and_user_isolation(app_ctx, client):
    _register_and_login(client, full_name="Priya Nair", email="priya@example.com")

    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    priya = repo.get_user_by_email("priya@example.com")
    priya_acc = repo.get_account_by_user_id(priya["user_id"])

    # Update Priya's account balance & insert real transactions
    now_iso = datetime.now(timezone.utc).isoformat()
    with repo._connect() as conn:
        conn.execute(
            "UPDATE accounts SET balance_paise = ? WHERE account_id = ?",
            (1300000, priya_acc["account_id"]),  # ₹ 13,000
        )
        conn.commit()

    repo.create_transaction(
        {
            "transaction_id": "TXN-1",
            "user_id": priya["user_id"],
            "account_id": priya_acc["account_id"],
            "tx_type": "DEPOSIT",
            "amount_paise": 2000000,  # ₹ 20,000
            "description": "Salary deposit",
            "status": "SUCCESS",
            "created_at": now_iso,
        }
    )
    repo.create_transaction(
        {
            "transaction_id": "TXN-2",
            "user_id": priya["user_id"],
            "account_id": priya_acc["account_id"],
            "tx_type": "WITHDRAWAL",
            "amount_paise": 200000,  # ₹ 2,000
            "description": "ATM withdrawal",
            "status": "SUCCESS",
            "created_at": now_iso,
        }
    )
    repo.create_transaction(
        {
            "transaction_id": "TXN-3",
            "user_id": priya["user_id"],
            "account_id": priya_acc["account_id"],
            "tx_type": "TRANSFER_OUT",
            "amount_paise": 500000,  # ₹ 5,000
            "counterparty_account": "CB9999999999",
            "description": "Rent transfer",
            "status": "SUCCESS",
            "created_at": now_iso,
        }
    )

    resp = client.get("/dashboard")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "₹ 13,000" in html
    assert "₹ 20,000" in html
    assert "₹ 2,000" in html
    assert "₹ 5,000" in html
    assert "+₹20,000" in html
    assert "-₹2,000" in html
    assert "-₹5,000" in html
    assert "No transactions yet" not in html

    # Verify Chart.js JSON payload reflects real 27,000 volume for current month
    match = re.search(
        r'<script id="cbDashboardChartData" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    assert match is not None
    chart_payload = json.loads(match.group(1))
    assert len(chart_payload["labels"]) == 6
    assert chart_payload["volume"][-1] == 27000.0
    assert chart_payload["has_activity"] is True

    # Log out and register/login as another user -> must NOT see Priya's balances or transactions
    client.post("/logout")
    _register_and_login(client, full_name="Rohan Das", email="rohan@example.com")
    rohan_html = client.get("/dashboard").get_data(as_text=True)
    assert "Welcome back, Rohan Das!" in rohan_html
    assert "₹ 13,000" not in rohan_html
    assert "Priya Nair" not in rohan_html
    assert "No transactions yet" in rohan_html


def test_sidebar_navigation_and_logout_protection(client):
    _register_and_login(client, full_name="Nav Tester", email="nav@example.com")

    for path in (
        "/dashboard",
        "/account",
        "/deposit",
        "/withdraw",
        "/transfer",
        "/transactions",
        "/analytics",
        "/notifications",
        "/profile",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed"
        assert "cbSidebar" in resp.get_data(as_text=True)

    # Logout and verify protected access blocked
    logout_resp = client.post("/logout", follow_redirects=False)
    assert logout_resp.status_code == 302
    assert logout_resp.headers["Location"].endswith("/login")

    for protected in ("/dashboard", "/account"):
        unauth = client.get(protected, follow_redirects=False)
        assert unauth.status_code == 302
        assert f"/login?next={protected}" in unauth.headers["Location"]
