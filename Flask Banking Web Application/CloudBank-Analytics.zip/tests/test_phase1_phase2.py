"""Smoke tests for Phase 1 (app structure) and Phase 2 (landing page)."""

from app import create_app


def test_landing_page_renders_reference_sections():
    app = create_app("testing")
    client = app.test_client()

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Navbar & brand
    assert "CloudBank" in html
    assert "Analytics" in html
    assert "Home" in html
    assert "Features" in html
    assert "About" in html
    assert "Login" in html
    assert "Get Started" in html

    # Hero copy & CTAs
    assert "SMART DIGITAL BANKING PLATFORM" in html
    assert "Banking Made Smarter." in html
    assert "Made Simpler." in html
    assert "Open Your Account" in html
    assert "Secure &amp; Reliable" in html
    assert "Fast Transactions" in html
    assert "Smart Analytics" in html

    # Six feature cards
    for title in (
        "Account Management",
        "Money Transfers",
        "Transaction History",
        "Financial Analytics",
        "Security &amp; Alerts",
        "Cloud Hosted Banking",
    ):
        assert title in html


def test_public_and_protected_routes_status(tmp_path):
    app = create_app("testing")
    app.config["LOCAL_DB_PATH"] = str(tmp_path / "phase12.db")
    client = app.test_client()

    for path in ("/login", "/register", "/forgot-password"):
        resp = client.get(path)
        assert resp.status_code == 200, f"Public route {path} returned {resp.status_code}"

    for path in (
        "/dashboard",
        "/deposit",
        "/withdraw",
        "/transfer",
        "/transactions",
        "/analytics",
        "/profile",
        "/notifications",
    ):
        resp = client.get(path)
        assert resp.status_code == 302, f"Protected route {path} did not redirect"
        assert "/login" in resp.headers["Location"]
