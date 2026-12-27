import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

PLACEHOLDER_SECRET = "dev-secret-change-me"


def _database_url():
    url = os.environ.get("DATABASE_URL", "sqlite:///med_verify.db")  # SQLite for easy local dev
    # Some hosts still give "postgres://", which SQLAlchemy 2 no longer accepts
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    APP_ENV = os.environ.get("APP_ENV", "development")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", PLACEHOLDER_SECRET)
    SECRET_KEY = os.environ.get("SECRET_KEY", PLACEHOLDER_SECRET)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=12)

    # Websites allowed to call the API from a browser (comma-separated)
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.environ.get(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]

    # Only turn this on when the app really sits behind a host's proxy
    BEHIND_PROXY = os.environ.get("BEHIND_PROXY") == "1"