"""Configuration, read from environment variables.

Every setting has a default that works for local development, so the app
runs with no configuration at all. See `.env.example` for the full list.
"""

import os
import secrets
import time
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def database_uri(url: str | None) -> str:
    """Return a SQLAlchemy URL for `url`, defaulting to a local SQLite file.

    Hosting providers hand out `postgres://` or `postgresql://` URLs. Both
    are pointed at the psycopg 3 driver this project installs.
    """
    url = (url or "").strip()
    if not url:
        # Relative SQLite paths are resolved inside Flask's instance folder.
        return "sqlite:///expenses.db"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def timezone(name: str | None) -> ZoneInfo:
    """Return the zone used to decide what "today" is."""
    try:
        return ZoneInfo((name or "UTC").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def load_or_create_secret_key(instance_path: str) -> str:
    """Return a persistent random secret key stored in the instance folder.

    Used only when SECRET_KEY is not set, so local development needs no setup
    and there is never a hard-coded key. In production set SECRET_KEY: the
    instance folder is usually wiped on each deploy, which would sign
    everyone out.
    """
    path = Path(instance_path) / "secret_key"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # O_EXCL makes creation atomic when several workers start together.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as handle:
            handle.write(secrets.token_hex(32))
    # Another worker may have created the file a moment ago and not written
    # to it yet, so give it a second before giving up.
    for _ in range(20):
        key = path.read_text().strip()
        if key:
            return key
        time.sleep(0.05)
    raise RuntimeError(f"{path} is empty. Delete it, or set SECRET_KEY.")


def default_config() -> dict:
    env = os.environ.get
    return {
        "SECRET_KEY": env("SECRET_KEY") or None,
        "SQLALCHEMY_DATABASE_URI": database_uri(env("DATABASE_URL")),
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
        # Sessions
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": timedelta(days=30),
        # Forms and uploads
        "WTF_CSRF_TIME_LIMIT": None,  # CSRF tokens live as long as the session
        "MAX_CONTENT_LENGTH": 1 * 1024 * 1024,
        # Static files are fingerprinted (see app.static_fingerprint), so
        # browsers may cache them for a long time.
        "SEND_FILE_MAX_AGE_DEFAULT": timedelta(days=365),
        # Rate limiting
        "RATELIMIT_STORAGE_URI": env("RATELIMIT_STORAGE_URI", "memory://"),
        "RATELIMIT_HEADERS_ENABLED": True,
        # Number of reverse proxies in front of the app whose X-Forwarded-*
        # headers are trusted. Hosting platforms have one; use 0 if the app
        # is exposed directly.
        "TRUSTED_PROXIES": int(env("TRUSTED_PROXIES", "1")),
        # App settings
        "CURRENCY_SYMBOL": env("CURRENCY_SYMBOL", "₹"),
        "TIMEZONE": timezone(env("APP_TIMEZONE")),
        "ALLOW_SIGNUP": env("ALLOW_SIGNUP", "1").lower() not in ("0", "false", "no"),
    }
