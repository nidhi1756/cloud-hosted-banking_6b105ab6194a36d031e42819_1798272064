"""Tests for Step 5: Transaction History, Search, Filters, Pagination, CSV Export, and Isolation."""

import csv
import io
from datetime import datetime, timezone

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "step5_test.db")
    return app


def _register_and_login(app_ctx, full_name, email, password="Password123"):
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


def test_transaction_history_search_filter_date_pagination_csv_and_isolation(app_ctx):
    client_a, user_a, acc_a = _register_and_login(app_ctx, "User Alpha", "alpha@example.com")
    client_b, user_b, acc_b = _register_and_login(app_ctx, "User Beta", "beta@example.com")

    # Seed transactions for User A (12 transactions to verify pagination) + 1 for User B
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    for idx in range(1, 13):
        tx_type = "DEPOSIT" if idx % 3 == 1 else ("WITHDRAWAL" if idx % 3 == 2 else "TRANSFER_OUT")
        day = f"{min(idx, 28):02d}"
        repo.create_transaction(
            {
                "transaction_id": f"TXN-ALPHA-{idx:02d}",
                "user_id": user_a["user_id"],
                "account_id": acc_a["account_id"],
                "tx_type": tx_type,
                "amount_paise": idx * 10000,
                "counterparty_account": acc_b["account_number"] if tx_type == "TRANSFER_OUT" else None,
                "description": f"Alpha entry {idx} {'bonus' if idx == 1 else 'regular'}",
                "status": "SUCCESS",
                "reference_id": f"REF-A{idx:02d}",
                "created_at": f"2026-12-{day}T10:00:00+00:00",
            }
        )

    repo.create_transaction(
        {
            "transaction_id": "TXN-BETA-SECRET",
            "user_id": user_b["user_id"],
            "account_id": acc_b["account_id"],
            "tx_type": "DEPOSIT",
            "amount_paise": 999900,
            "description": "Beta confidential salary",
            "status": "SUCCESS",
            "reference_id": "REF-B01",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )

    # 1. Default view (page 1, newest first -> 10 rows, User Beta NEVER exposed)
    page1 = client_a.get("/transactions").get_data(as_text=True)
    assert "TXN-ALPHA-12" in page1
    assert "TXN-ALPHA-03" in page1
    assert "TXN-ALPHA-01" not in page1  # on page 2
    assert "TXN-BETA-SECRET" not in page1
    assert "Beta confidential salary" not in page1

    # 2. Pagination page 2 shows older items
    page2 = client_a.get("/transactions?page=2").get_data(as_text=True)
    assert "TXN-ALPHA-02" in page2
    assert "TXN-ALPHA-01" in page2

    # 3. Search by description & transaction ID
    search_desc = client_a.get("/transactions?q=bonus").get_data(as_text=True)
    assert "TXN-ALPHA-01" in search_desc
    assert "TXN-ALPHA-12" not in search_desc

    search_id = client_a.get("/transactions?q=TXN-ALPHA-05").get_data(as_text=True)
    assert "TXN-ALPHA-05" in search_id
    assert "TXN-ALPHA-06" not in search_id

    # 4. Filter by type
    only_dep = client_a.get("/transactions?type=deposit").get_data(as_text=True)
    assert "TXN-ALPHA-10" in only_dep
    assert "TXN-ALPHA-11" not in only_dep

    only_wdraw = client_a.get("/transactions?type=withdrawal").get_data(as_text=True)
    assert "TXN-ALPHA-11" in only_wdraw
    assert "TXN-ALPHA-10" not in only_wdraw

    only_txf = client_a.get("/transactions?type=transfer").get_data(as_text=True)
    assert "TXN-ALPHA-12" in only_txf
    assert "TXN-ALPHA-10" not in only_txf

    # 5. Date filter
    date_filtered = client_a.get(
        "/transactions?date_from=2026-12-05&date_to=2026-12-07"
    ).get_data(as_text=True)
    assert "TXN-ALPHA-05" in date_filtered
    assert "TXN-ALPHA-07" in date_filtered
    assert "TXN-ALPHA-08" not in date_filtered

    # 6. CSV export reflects active filters & isolates User B
    csv_resp = client_a.get("/transactions/export?type=deposit")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["Content-Type"]
    rows = list(csv.reader(io.StringIO(csv_resp.get_data(as_text=True))))
    assert rows[0][0] == "Transaction ID"
    exported_ids = [r[0] for r in rows[1:]]
    assert exported_ids == ["TXN-ALPHA-10", "TXN-ALPHA-07", "TXN-ALPHA-04", "TXN-ALPHA-01"]
    assert "TXN-BETA-SECRET" not in exported_ids

    # 7. User Beta only sees Beta's own transaction
    beta_html = client_b.get("/transactions").get_data(as_text=True)
    assert "TXN-BETA-SECRET" in beta_html
    assert "TXN-ALPHA-12" not in beta_html
