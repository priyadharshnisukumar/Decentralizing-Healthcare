"""Application configuration. Secrets come from environment variables / .env."""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _resolve(path_value):
    path = Path(path_value)
    return str(path if path.is_absolute() else BASE_DIR / path)


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    FILE_ENCRYPTION_KEY = os.environ.get("FILE_ENCRYPTION_KEY")

    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        "sqlite:///" + str(BASE_DIR / "instance" / "healthcare.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Uploaded (encrypted) files live OUTSIDE app/static.
    UPLOAD_FOLDER = _resolve(os.environ.get("UPLOAD_FOLDER", "uploads"))
    MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))
    MAX_CONTENT_LENGTH = (MAX_UPLOAD_MB + 2) * 1024 * 1024  # small allowance for form fields
    ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}

    # Sessions
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=60)  # sliding idle timeout

    # Login throttling
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15

    # Search
    SEARCH_MIN_CHARS = 2
    SEARCH_MAX_RESULTS = 8

    WTF_CSRF_TIME_LIMIT = 3600
