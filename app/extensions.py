"""Flask extensions, created unbound so the app factory can initialise them."""

from flask import current_app, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from sqlalchemy import MetaData

# Explicit constraint names keep Alembic migrations portable between SQLite
# and PostgreSQL.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

db = SQLAlchemy(metadata=MetaData(naming_convention=NAMING_CONVENTION))
migrate = Migrate()
csrf = CSRFProtect()
login_manager = LoginManager()


def visitor_address() -> str:
    """The address that rate limits count by.

    CLIENT_IP_HEADER names a header the hosting platform sets to it. Without
    one, or if the header is missing, it comes from the connection, after
    TRUSTED_PROXIES is applied.
    """
    header = current_app.config["CLIENT_IP_HEADER"]
    address = request.headers.get(header, "").strip() if header else ""
    return address or get_remote_address()


limiter = Limiter(key_func=visitor_address)
