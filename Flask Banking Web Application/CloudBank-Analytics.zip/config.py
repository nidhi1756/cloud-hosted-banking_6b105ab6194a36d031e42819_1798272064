"""Environment-based application configuration for CloudBank Analytics."""

import os
from datetime import timedelta


class Config:
    """Base configuration shared across environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-cloudbank-secret-change-in-production")
    APP_NAME = "CloudBank Analytics"
    APP_TITLE = (
        "Cloud-hosted Banking Data Analytics and Reporting System on AWS "
        "using EC2, DynamoDB, and IAM Integration"
    )

    # Session and cookie security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)

    # Storage backend: "local" for local JSON/SQLite simulation, "dynamodb" for AWS
    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "local")
    LOCAL_DB_PATH = os.environ.get(
        "LOCAL_DB_PATH",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "cloudbank.db"),
    )

    # AWS configuration (uses IAM Role on EC2 when deployed; never hardcode keys)
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
    DYNAMODB_USERS_TABLE = os.environ.get("DYNAMODB_USERS_TABLE", "CloudBank_Users")
    DYNAMODB_ACCOUNTS_TABLE = os.environ.get("DYNAMODB_ACCOUNTS_TABLE", "CloudBank_Accounts")
    DYNAMODB_TRANSACTIONS_TABLE = os.environ.get(
        "DYNAMODB_TRANSACTIONS_TABLE", "CloudBank_Transactions"
    )
    DYNAMODB_NOTIFICATIONS_TABLE = os.environ.get(
        "DYNAMODB_NOTIFICATIONS_TABLE", "CloudBank_Notifications"
    )
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")

    # Optional OAuth providers (only displayed when explicitly configured)
    GOOGLE_OAUTH_ENABLED = bool(os.environ.get("GOOGLE_CLIENT_ID"))
    MICROSOFT_OAUTH_ENABLED = bool(os.environ.get("MICROSOFT_CLIENT_ID"))

    # Rate limiting defaults
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS = int(os.environ.get("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "5"))
    LOGIN_RATE_LIMIT_WINDOW_SECONDS = int(
        os.environ.get("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "300")
    )


class DevelopmentConfig(Config):
    """Development configuration."""

    DEBUG = True


class TestingConfig(Config):
    """Testing configuration."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    """Production configuration for AWS EC2 deployment."""

    DEBUG = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
