"""Tests for Phase 3: registration, authentication, logout, CSRF, and route protection."""

import re

import pytest

from app import create_app
from services.auth_service import clear_rate_limit_store
from services.repository import LocalSQLiteRepository


@pytest.fixture()
def app_ctx(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "test_cloudbank.db")
    return app


@pytest.fixture()
def client(app_ctx):
    return app_ctx.test_client()


def _register_sample_user(client, email="shri.raksha@example.com", password="Password123"):
    return client.post(
        "/register",
        data={
            "full_name": "Shri Raksha",
            "email": email,
            "phone": "+91 98765 43210",
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=False,
    )


def test_login_and_register_pages_render_reference_elements(client):
    login_html = client.get("/login").get_data(as_text=True)
    assert "Welcome Back!" in login_html
    assert "Login to your account" in login_html
    assert "Remember Me" in login_html
    assert "Forgot Password?" in login_html
    assert "data-toggle-password=\"loginPassword\"" in login_html
    assert "Register" in login_html

    reg_html = client.get("/register").get_data(as_text=True)
    assert "Create Account" in reg_html
    assert "Join CloudBank Analytics today!" in reg_html
    assert "Full Name" in reg_html
    assert "Email Address" in reg_html
    assert "Phone Number" in reg_html
    assert "data-toggle-password=\"regPassword\"" in reg_html
    assert "data-toggle-password=\"regConfirmPassword\"" in reg_html


def test_registration_creates_hashed_user_and_account(app_ctx, client):
    resp = _register_sample_user(client)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    repo = LocalSQLiteRepository(app_ctx.config["LOCAL_DB_PATH"])
    user = repo.get_user_by_email("shri.raksha@example.com")
    assert user is not None
    assert user["full_name"] == "Shri Raksha"
    assert user["password_hash"] != "Password123"
    assert user["password_hash"].startswith(("scrypt:", "pbkdf2:"))

    account = repo.get_account_by_user_id(user["user_id"])
    assert account is not None
    assert account["account_number"].startswith("CB")
    assert account["balance_paise"] == 0


def test_duplicate_email_registration_is_rejected(client):
    first = _register_sample_user(client, email="dup@example.com")
    assert first.status_code == 302

    second = _register_sample_user(client, email="DUP@example.com")
    assert second.status_code == 409
    assert "already exists" in second.get_data(as_text=True).lower()


def test_password_mismatch_is_rejected(client):
    resp = client.post(
        "/register",
        data={
            "full_name": "Test User",
            "email": "mismatch@example.com",
            "phone": "9876543210",
            "password": "Password123",
            "confirm_password": "Password999",
        },
    )
    assert resp.status_code == 400
    assert "Passwords do not match." in resp.get_data(as_text=True)


def test_login_success_and_logout_flow(client):
    _register_sample_user(client, email="customer@example.com", password="Password123")

    login_resp = client.post(
        "/login",
        data={
            "email": "customer@example.com",
            "password": "Password123",
            "remember_me": "1",
        },
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["Location"].endswith("/dashboard")

    dash_resp = client.get("/dashboard")
    assert dash_resp.status_code == 200
    assert "Shri Raksha" in dash_resp.get_data(as_text=True)

    logout_resp = client.post("/logout", follow_redirects=False)
    assert logout_resp.status_code == 302
    assert logout_resp.headers["Location"].endswith("/login")

    after_logout = client.get("/dashboard", follow_redirects=False)
    assert after_logout.status_code == 302
    assert "/login" in after_logout.headers["Location"]


def test_incorrect_password_is_rejected(client):
    _register_sample_user(client, email="wrongpw@example.com", password="Password123")

    resp = client.post(
        "/login",
        data={"email": "wrongpw@example.com", "password": "WrongPassword1"},
    )
    assert resp.status_code == 401
    assert "Invalid email address or password." in resp.get_data(as_text=True)


def test_unauthorized_dashboard_and_banking_routes_redirect_to_login(client):
    for route in ("/dashboard", "/deposit", "/withdraw", "/transfer", "/transactions", "/analytics", "/profile", "/notifications"):
        resp = client.get(route, follow_redirects=False)
        assert resp.status_code == 302
        assert f"/login?next={route}" in resp.headers["Location"]


def test_csrf_protection_enforced_when_enabled(tmp_path):
    clear_rate_limit_store()
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "csrf.db")
    app.config["WTF_CSRF_ENABLED"] = True
    csrf_client = app.test_client()

    # Missing CSRF token -> 400
    bad_post = csrf_client.post(
        "/register",
        data={
            "full_name": "Csrf User",
            "email": "csrf@example.com",
            "phone": "9876543210",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert bad_post.status_code == 400

    # Valid CSRF token from GET /register -> 302
    reg_html = csrf_client.get("/register").get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', reg_html)
    assert match is not None
    good_post = csrf_client.post(
        "/register",
        data={
            "csrf_token": match.group(1),
            "full_name": "Csrf User",
            "email": "csrf@example.com",
            "phone": "9876543210",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=False,
    )
    assert good_post.status_code == 302
