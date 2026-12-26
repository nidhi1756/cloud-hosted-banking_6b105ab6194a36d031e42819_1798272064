"""Tests for Step 7: Customer Profile Management and Change Password."""

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "step7_test.db")
    return app


def _register_and_login(app_ctx, full_name="Shri Raksha", email="shri@example.com", password="Password123"):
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
    return c


def test_profile_view_and_unauthorized_protection(app_ctx):
    unauth = app_ctx.test_client().get("/profile", follow_redirects=False)
    assert unauth.status_code == 302
    assert "/login" in unauth.headers["Location"]

    client = _register_and_login(app_ctx)
    html = client.get("/profile").get_data(as_text=True)
    assert "My Profile" in html
    assert "Shri Raksha" in html
    assert "shri@example.com" in html
    assert "Digital Savings" in html
    assert "ACTIVE" in html
    assert "password_hash" not in html


def test_profile_update_validation_and_immutable_fields(app_ctx):
    client = _register_and_login(app_ctx)
    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    original_user = repo.get_user_by_email("shri@example.com")
    original_acc = repo.get_account_by_user_id(original_user["user_id"])

    # Invalid email rejected
    bad_email = client.post(
        "/profile/update",
        data={"full_name": "Shri Raksha", "email": "not-an-email", "phone": "9876543210"},
    )
    assert bad_email.status_code == 400
    assert "valid email" in bad_email.get_data(as_text=True).lower()

    # Invalid phone rejected
    bad_phone = client.post(
        "/profile/update",
        data={"full_name": "Shri Raksha", "email": "shri@example.com", "phone": "123"},
    )
    assert bad_phone.status_code == 400
    assert "valid phone" in bad_phone.get_data(as_text=True).lower()

    # Valid update saves permitted fields and ignores tampered immutable fields
    ok = client.post(
        "/profile/update",
        data={
            "full_name": "Shri Raksha Rao",
            "email": "shri.rao@example.com",
            "phone": "+91 99887 76655",
            "account_number": "CB0000000000",
            "balance_paise": "999999999",
        },
    )
    assert ok.status_code == 200
    html = ok.get_data(as_text=True)
    assert "Shri Raksha Rao" in html
    assert "shri.rao@example.com" in html

    updated_user = repo.get_user_by_id(original_user["user_id"])
    updated_acc = repo.get_account_by_user_id(original_user["user_id"])
    assert updated_user["full_name"] == "Shri Raksha Rao"
    assert updated_user["email"] == "shri.rao@example.com"
    assert updated_acc["account_number"] == original_acc["account_number"]
    assert updated_acc["balance_paise"] == original_acc["balance_paise"]


def test_change_password_verification_and_update(app_ctx):
    client = _register_and_login(app_ctx, email="pwuser@example.com", password="Password123")

    # Wrong current password rejected
    wrong = client.post(
        "/profile/password",
        data={
            "current_password": "WrongPassword1",
            "new_password": "NewPassword456",
            "confirm_new_password": "NewPassword456",
        },
    )
    assert wrong.status_code == 401
    assert "Current password is incorrect" in wrong.get_data(as_text=True)

    # Valid password change succeeds
    ok = client.post(
        "/profile/password",
        data={
            "current_password": "Password123",
            "new_password": "NewPassword456",
            "confirm_new_password": "NewPassword456",
        },
    )
    assert ok.status_code == 200
    assert "updated securely" in ok.get_data(as_text=True)

    # Verify new password works on re-login and old password fails
    client.post("/logout")
    old_login = client.post("/login", data={"email": "pwuser@example.com", "password": "Password123"})
    assert old_login.status_code == 401

    new_login = client.post(
        "/login",
        data={"email": "pwuser@example.com", "password": "NewPassword456"},
        follow_redirects=False,
    )
    assert new_login.status_code == 302
    assert new_login.headers["Location"].endswith("/dashboard")
