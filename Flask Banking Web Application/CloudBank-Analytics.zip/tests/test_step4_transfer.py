"""Tests for Step 4: Atomic Money Transfer module."""

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "step4_test.db")
    return app


def _setup_user(app_ctx, full_name, email, password="Password123", deposit_amount=None):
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
    if deposit_amount:
        c.post(
            "/deposit",
            data={"amount": deposit_amount, "idempotency_key": f"seed-{email}"},
        )
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    user = repo.get_user_by_email(email)
    account = repo.get_account_by_user_id(user["user_id"])
    return c, user, account


def test_transfer_success_and_atomic_balances(app_ctx):
    sender_client, sender_user, sender_acc = _setup_user(
        app_ctx, "Alice Sender", "alice@example.com", deposit_amount="15000"
    )
    recipient_client, recipient_user, recipient_acc = _setup_user(
        app_ctx, "Bob Receiver", "bob@example.com", deposit_amount="1000"
    )

    # Recipient lookup endpoint works and never leaks private info
    lookup = sender_client.get(
        f"/api/recipient-lookup?account_number={recipient_acc['account_number']}"
    )
    assert lookup.status_code == 200
    payload = lookup.get_json()
    assert payload["found"] is True
    assert payload["recipient"]["owner_name"] == "Bob Receiver"
    assert "email" not in payload["recipient"]
    assert "balance_paise" not in payload["recipient"]

    # Execute transfer
    resp = sender_client.post(
        "/transfer",
        data={
            "recipient_account": recipient_acc["account_number"],
            "amount": "4500.50",
            "description": "Project split",
            "idempotency_key": "txf-ok-1",
        },
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Transfer Completed!" in html
    assert "Bob Receiver" in html
    assert "₹ 10,499.50" in html

    # Duplicate transfer blocked
    dup = sender_client.post(
        "/transfer",
        data={
            "recipient_account": recipient_acc["account_number"],
            "amount": "4500.50",
            "description": "Project split",
            "idempotency_key": "txf-ok-1",
        },
    )
    assert dup.status_code == 409

    # Check both balances & both ledger records
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    assert repo.get_account_by_user_id(sender_user["user_id"])["balance_paise"] == 1049950
    assert repo.get_account_by_user_id(recipient_user["user_id"])["balance_paise"] == 550050

    sender_txs = repo.get_transactions_by_user(sender_user["user_id"])
    recipient_txs = repo.get_transactions_by_user(recipient_user["user_id"])
    assert any(t["tx_type"] == "TRANSFER_OUT" and t["amount_paise"] == 450050 for t in sender_txs)
    assert any(t["tx_type"] == "TRANSFER_IN" and t["amount_paise"] == 450050 for t in recipient_txs)


def test_transfer_validation_and_rollback_consistency(app_ctx):
    sender_client, sender_user, sender_acc = _setup_user(
        app_ctx, "Alice", "alice2@example.com", deposit_amount="2000"
    )
    _, recipient_user, recipient_acc = _setup_user(
        app_ctx, "Bob", "bob2@example.com", deposit_amount="500"
    )

    # Invalid recipient
    bad_rec = sender_client.post(
        "/transfer",
        data={"recipient_account": "CB0000000000", "amount": "100", "idempotency_key": "t1"},
    )
    assert bad_rec.status_code == 404

    # Self-transfer rejected
    self_txf = sender_client.post(
        "/transfer",
        data={"recipient_account": sender_acc["account_number"], "amount": "100", "idempotency_key": "t2"},
    )
    assert self_txf.status_code == 400
    assert "Self-transfer is not allowed" in self_txf.get_data(as_text=True)

    # Insufficient balance rejected
    over_txf = sender_client.post(
        "/transfer",
        data={"recipient_account": recipient_acc["account_number"], "amount": "5000", "idempotency_key": "t3"},
    )
    assert over_txf.status_code == 400
    assert "Insufficient account balance" in over_txf.get_data(as_text=True)

    # Invalid negative amount rejected
    neg_txf = sender_client.post(
        "/transfer",
        data={"recipient_account": recipient_acc["account_number"], "amount": "-50", "idempotency_key": "t4"},
    )
    assert neg_txf.status_code == 400

    # Verify both balances remained completely untouched after all failures
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    assert repo.get_account_by_user_id(sender_user["user_id"])["balance_paise"] == 200000
    assert repo.get_account_by_user_id(recipient_user["user_id"])["balance_paise"] == 50000
