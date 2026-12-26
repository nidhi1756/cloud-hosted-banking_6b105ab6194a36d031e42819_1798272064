"""End-to-end integration test verifying Dashboard updates after Deposit, Withdrawal, and Transfer."""

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "integration_test.db")
    return app


def test_dashboard_updates_dynamically_after_deposit_withdrawal_and_transfer(app_ctx):
    sender = app_ctx.test_client()
    recipient = app_ctx.test_client()

    # Register and log in sender + recipient
    for c, name, email in (
        (sender, "Ananya Verma", "ananya@example.com"),
        (recipient, "Vikram Rao", "vikram@example.com"),
    ):
        c.post(
            "/register",
            data={
                "full_name": name,
                "email": email,
                "phone": "9876543210",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        c.post("/login", data={"email": email, "password": "Password123"})

    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    vikram_acc = repo.get_account_by_user_id(
        repo.get_user_by_email("vikram@example.com")["user_id"]
    )

    # 1. Deposit ₹ 25,000
    sender.post(
        "/deposit",
        data={"amount": "25000", "description": "Initial funding", "idempotency_key": "k1"},
    )
    # 2. Withdraw ₹ 5,000
    sender.post(
        "/withdraw",
        data={"amount": "5000", "description": "Cash ATM", "idempotency_key": "k2"},
    )
    # 3. Transfer ₹ 7,500 to Vikram
    sender.post(
        "/transfer",
        data={
            "recipient_account": vikram_acc["account_number"],
            "amount": "7500",
            "description": "Consulting fee",
            "idempotency_key": "k3",
        },
    )

    # Sender dashboard reflects exact updated totals (25,000 - 5,000 - 7,500 = 12,500)
    sender_dash = sender.get("/dashboard").get_data(as_text=True)
    assert "₹ 12,500" in sender_dash
    assert "₹ 25,000" in sender_dash
    assert "₹ 5,000" in sender_dash
    assert "₹ 7,500" in sender_dash
    assert "+₹25,000" in sender_dash
    assert "-₹5,000" in sender_dash
    assert "-₹7,500" in sender_dash

    # Recipient dashboard reflects received transfer (₹ 7,500)
    recipient_dash = recipient.get("/dashboard").get_data(as_text=True)
    assert "₹ 7,500" in recipient_dash
    assert "Transfer Received" in recipient_dash
    assert "+₹7,500" in recipient_dash
