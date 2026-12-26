"""Tests for Step 3: Deposit and Withdrawal operations."""

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "step3_test.db")
    return app


@pytest.fixture()
def client(app_ctx):
    return app_ctx.test_client()


def _register_and_login(client, email="step3@example.com", password="Password123"):
    client.post(
        "/register",
        data={
            "full_name": "Step3 Customer",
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


def test_deposit_success_validation_and_duplicate_protection(app_ctx, client):
    # Unauthorized deposit redirects
    unauth = client.post("/deposit", data={"amount": "500"}, follow_redirects=False)
    assert unauth.status_code == 302
    assert "/login" in unauth.headers["Location"]

    _register_and_login(client)

    # Zero, negative, and invalid amounts rejected
    for bad_amt in ("0", "-250", "abc", "10.123"):
        bad = client.post("/deposit", data={"amount": bad_amt, "idempotency_key": f"bad-{bad_amt}"})
        assert bad.status_code == 400
        assert "Deposit Successful!" not in bad.get_data(as_text=True)

    # Valid deposit succeeds
    ok = client.post(
        "/deposit",
        data={
            "amount": "10000.50",
            "description": "Opening deposit",
            "idempotency_key": "dep-key-1",
        },
    )
    assert ok.status_code == 200
    html = ok.get_data(as_text=True)
    assert "Deposit Successful!" in html
    assert "₹ 10,000.50" in html

    # Duplicate submission with same idempotency_key is blocked
    dup = client.post(
        "/deposit",
        data={
            "amount": "10000.50",
            "description": "Opening deposit",
            "idempotency_key": "dep-key-1",
        },
    )
    assert dup.status_code == 409
    assert "Duplicate submission detected" in dup.get_data(as_text=True)

    # Verify DB balance is only credited once (1000050 paise)
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    user = repo.get_user_by_email("step3@example.com")
    account = repo.get_account_by_user_id(user["user_id"])
    assert account["balance_paise"] == 1000050


def test_withdrawal_success_insufficient_balance_and_duplicate_protection(app_ctx, client):
    # Unauthorized withdrawal redirects
    unauth = client.post("/withdraw", data={"amount": "100"}, follow_redirects=False)
    assert unauth.status_code == 302
    assert "/login" in unauth.headers["Location"]

    _register_and_login(client, email="wdraw@example.com")
    client.post("/deposit", data={"amount": "5000", "idempotency_key": "seed-5000"})

    # Insufficient balance rejected
    over = client.post(
        "/withdraw",
        data={"amount": "6000", "description": "Too much", "idempotency_key": "w-over"},
    )
    assert over.status_code == 400
    assert "Insufficient account balance" in over.get_data(as_text=True)

    # Invalid amount rejected
    bad = client.post(
        "/withdraw",
        data={"amount": "-50", "idempotency_key": "w-neg"},
    )
    assert bad.status_code == 400

    # Valid withdrawal succeeds
    ok = client.post(
        "/withdraw",
        data={"amount": "1500", "description": "ATM cash", "idempotency_key": "w-ok-1"},
    )
    assert ok.status_code == 200
    html = ok.get_data(as_text=True)
    assert "Withdrawal Successful!" in html
    assert "₹ 3,500" in html

    # Duplicate withdrawal blocked
    dup = client.post(
        "/withdraw",
        data={"amount": "1500", "description": "ATM cash", "idempotency_key": "w-ok-1"},
    )
    assert dup.status_code == 409

    # Confirm final balance and dashboard totals
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    user = repo.get_user_by_email("wdraw@example.com")
    account = repo.get_account_by_user_id(user["user_id"])
    assert account["balance_paise"] == 350000

    dash = client.get("/dashboard").get_data(as_text=True)
    assert "₹ 3,500" in dash
    assert "₹ 5,000" in dash
    assert "₹ 1,500" in dash
