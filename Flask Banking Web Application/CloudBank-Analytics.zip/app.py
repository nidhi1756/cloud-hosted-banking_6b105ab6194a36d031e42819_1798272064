"""Main Flask application factory for CloudBank Analytics."""

import os
import secrets
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, abort, render_template, request, session

from config import config_by_name


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure the CloudBank Analytics Flask application."""
    load_dotenv()

    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    cfg = config_by_name.get(env_name, config_by_name["development"])

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(cfg)
    os.makedirs(app.instance_path, exist_ok=True)

    _register_security(app)
    _register_blueprints(app)
    _register_context_processors(app)
    _register_error_handlers(app)

    return app


def _register_security(app: Flask) -> None:
    """Register CSRF validation and standard HTTP security headers."""

    def generate_csrf_token() -> str:
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return session["_csrf_token"]

    app.jinja_env.globals["csrf_token"] = generate_csrf_token

    @app.before_request
    def csrf_protect() -> None:
        if not app.config.get("WTF_CSRF_ENABLED", True):
            return
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            token = session.get("_csrf_token")
            submitted = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not token or not submitted or not secrets.compare_digest(token, submitted):
                abort(400, description="Invalid or missing CSRF token.")

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


def _register_blueprints(app: Flask) -> None:
    """Register all route blueprints."""
    from routes.analytics import analytics_bp
    from routes.auth import auth_bp
    from routes.banking import banking_bp
    from routes.dashboard import dashboard_bp
    from routes.profile import profile_bp
    from routes.transactions import transactions_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(banking_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(profile_bp)


def _register_context_processors(app: Flask) -> None:
    """Inject shared template variables."""

    @app.context_processor
    def inject_globals():
        return {
            "app_name": app.config["APP_NAME"],
            "current_year": datetime.now(timezone.utc).year,
            "google_oauth_enabled": app.config["GOOGLE_OAUTH_ENABLED"],
            "microsoft_oauth_enabled": app.config["MICROSOFT_OAUTH_ENABLED"],
        }


def _register_error_handlers(app: Flask) -> None:
    """Register clean HTTP error pages."""

    @app.errorhandler(404)
    def page_not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_error):
        return render_template("errors/500.html"), 500


app = create_app()


if __name__ == "__main__":
    app.run(
        host=os.environ.get("FLASK_HOST", "127.0.0.1"),
        port=int(os.environ.get("FLASK_PORT", "5000")),
        debug=app.config.get("DEBUG", False),
    )
