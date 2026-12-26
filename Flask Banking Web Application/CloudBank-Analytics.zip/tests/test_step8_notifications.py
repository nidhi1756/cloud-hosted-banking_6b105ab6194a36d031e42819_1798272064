"""Tests for Step 8: Notification Management, Banking Hooks, and User Isolation."""

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.notification_service import create_notification
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "step8_test.db")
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


def test_notification_crud_unread_count_and_isolation(app_ctx):
    client_a, user_a, _acc_a = _setup_user(app_ctx, "User Alpha", "ntfa@example.com")
    client_b, user_b, _acc_b = _setup_user(app_ctx, "User Beta", "ntfb@example.com")

    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    # Create explicit notification for User A via service inside app context
    with app_ctx.app_context():
        created = create_notification(
            user_id=user_a["user_id"],
            notif_type="SECURITY",
            title="Security Check",
            message="Test security alert for Alpha.",
            reference_id="REF-SEC-1",
        )

    # Initial unread count for User A = 2 (welcome + security alert)
    assert repo.get_unread_notification_count(user_a["user_id"]) == 2
    assert repo.get_unread_notification_count(user_b["user_id"]) == 1

    # View notifications shows unread count and User A's items (never User B's)
    page = client_a.get("/notifications").get_data(as_text=True)
    assert "Security Check" in page
    assert "2 unread" in page

    # User B cannot mark or delete User A's notification
    client_b.post(f"/notifications/{created['notification_id']}/read")
    assert repo.get_unread_notification_count(user_a["user_id"]) == 2
    client_b.post(f"/notifications/{created['notification_id']}/delete")
    assert repo.get_unread_notification_count(user_a["user_id"]) == 2

    # User A marks single notification read -> unread drops from 2 to 1
    client_a.post(f"/notifications/{created['notification_id']}/read", follow_redirects=False)
    assert repo.get_unread_notification_count(user_a["user_id"]) == 1

    # Dashboard navbar badge reflects live unread count (1)
    dash_html = client_a.get("/dashboard").get_data(as_text=True)
    assert '<span class="cb-notif-count">1</span>' in dash_html

    # Mark all as read -> unread count becomes 0 and badge disappears
    client_a.post("/notifications/read-all", follow_redirects=False)
    assert repo.get_unread_notification_count(user_a["user_id"]) == 0
    dash_after = client_a.get("/dashboard").get_data(as_text=True)
    assert "cb-notif-count" not in dash_after

    # Delete notification removes it from User A's list
    client_a.post(f"/notifications/{created['notification_id']}/delete", follow_redirects=False)
    after_del = client_a.get("/notifications").get_data(as_text=True)
    assert "Security Check" not in after_del


def test_automatic_notifications_for_banking_profile_and_security(app_ctx):
    sender, sender_user, _ = _setup_user(app_ctx, "Sender One", "s1@example.com")
    recipient, recipient_user, recipient_acc = _setup_user(app_ctx, "Receiver Two", "r2@example.com")
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])

    # Clear initial welcome notifications so assertions focus on operation events
    repo.mark_all_notifications_read(sender_user["user_id"])

    # 1. Failed deposit must NOT generate success notification
    sender.post("/deposit", data={"amount": "-100", "idempotency_key": "bad-dep"})
    assert repo.get_unread_notification_count(sender_user["user_id"]) == 0

    # 2. Successful deposit generates DEPOSIT notification
    sender.post("/deposit", data={"amount": "10000", "idempotency_key": "good-dep"})
    s_notifs = repo.get_notifications_by_user(sender_user["user_id"])
    assert any(n["notif_type"] == "DEPOSIT" and "10,000.00" in n["message"] for n in s_notifs)

    # 3. Failed withdrawal (insufficient balance) must NOT generate notification
    count_before_fail = len(s_notifs)
    sender.post("/withdraw", data={"amount": "50000", "idempotency_key": "bad-wdraw"})
    assert len(repo.get_notifications_by_user(sender_user["user_id"])) == count_before_fail

    # 4. Successful withdrawal generates WITHDRAWAL notification
    sender.post("/withdraw", data={"amount": "2000", "idempotency_key": "good-wdraw"})
    s_notifs = repo.get_notifications_by_user(sender_user["user_id"])
    assert any(n["notif_type"] == "WITHDRAWAL" and "2,000.00" in n["message"] for n in s_notifs)

    # 5. Successful transfer notifies BOTH sender and recipient
    sender.post(
        "/transfer",
        data={
            "recipient_account": recipient_acc["account_number"],
            "amount": "3000",
            "idempotency_key": "good-txf",
        },
    )
    s_notifs = repo.get_notifications_by_user(sender_user["user_id"])
    r_notifs = repo.get_notifications_by_user(recipient_user["user_id"])
    assert any(n["notif_type"] == "TRANSFER" and "Sent ₹3,000.00" in n["message"] for n in s_notifs)
    assert any(n["notif_type"] == "TRANSFER" and "Received ₹3,000.00" in n["message"] for n in r_notifs)

    # 6. Profile update generates ACCOUNT notification; password change generates SECURITY notification
    sender.post(
        "/profile/update",
        data={"full_name": "Sender Updated", "email": "s1@example.com", "phone": "9998887776"},
    )
    sender.post(
        "/profile/password",
        data={
            "current_password": "Password123",
            "new_password": "Password456",
            "confirm_new_password": "Password456",
        },
    )
    s_notifs = repo.get_notifications_by_user(sender_user["user_id"])
    assert any(n["notif_type"] == "ACCOUNT" and "profile" in n["message"].lower() for n in s_notifs)
    assert any(n["notif_type"] == "SECURITY" and "password" in n["message"].lower() for n in s_notifs)
