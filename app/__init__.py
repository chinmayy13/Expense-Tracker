"""Expense Tracker: application factory."""

from __future__ import annotations

import os

from flask import Flask, render_template, request
from flask.sessions import SecureCookieSessionInterface
from flask_wtf.csrf import CSRFError
from sqlalchemy import event, select
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from app import config, utils
from app.categories import CATEGORIES
from app.extensions import csrf, db, limiter, login_manager, migrate

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

ERROR_MESSAGES = {
    400: ("That didn't go through", "The request was missing something. Go back and try again."),
    403: ("Not allowed", "You don't have access to that."),
    404: ("Page not found", "That page doesn't exist, or it isn't yours to see."),
    405: ("Not allowed", "That page can't be used that way."),
    413: ("Too large", "That request was too big to accept."),
    429: ("Slow down", "Too many attempts. Wait a minute, then try again."),
    500: ("Something broke", "That's on us. Try again in a moment."),
}


class _SessionInterface(SecureCookieSessionInterface):
    """Mark the session cookie Secure whenever the request came over HTTPS.

    This keeps plain-HTTP local development working (Safari drops Secure
    cookies on http://localhost) without a separate production switch.
    """

    def get_cookie_secure(self, app: Flask) -> bool:
        return request.is_secure


def _unicode_lower(value):
    """lower() for SQLite, used to compare text without regard to case.

    casefold() rather than lower(): lower() turns a final capital sigma into
    a different letter from one in mid-word, so "ΚΩΣ" would not match
    "ΚΩΣΤΑΣ". The Turkish dotted capital I is folded to a plain i first.
    """
    if not isinstance(value, str):
        return value
    return value.replace("\u0130", "i").casefold()


@event.listens_for(Engine, "connect")
def _configure_sqlite(dbapi_connection, _record) -> None:
    """Make SQLite behave like PostgreSQL where the app relies on it."""
    if type(dbapi_connection).__module__.startswith("sqlite3"):
        # Foreign keys are ignored unless asked for on every connection.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
        # The built-in lower() only folds ASCII, so a search for "épicerie"
        # would miss "Épicerie".
        dbapi_connection.create_function("lower", 1, _unicode_lower, deterministic=True)


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(config.default_config())
    if test_config:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = config.load_or_create_secret_key(app.instance_path)

    app.session_interface = _SessionInterface()
    proxies = app.config["TRUSTED_PROXIES"]
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = None  # no flash on the redirect to the login page

    from app import models  # noqa: F401  (registers the tables)
    from app.auth import bp as auth_bp
    from app.main import bp as main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    @login_manager.user_loader
    def load_user(token: str):
        return db.session.scalar(select(models.User).where(models.User.session_token == token))

    _register_templating(app)
    _register_security_headers(app)
    _register_error_handlers(app)
    return app


def _register_templating(app: Flask) -> None:
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True
    app.add_template_filter(utils.format_money, "money")
    app.add_template_filter(utils.format_money_compact, "money_compact")
    app.add_template_filter(utils.relative_day, "relative_day")
    app.add_template_global(utils.percent, "percent")

    @app.context_processor
    def inject_globals() -> dict:
        theme = request.cookies.get("theme")
        return {
            "categories": CATEGORIES,
            "currency_symbol": app.config["CURRENCY_SYMBOL"],
            "indian_grouping": utils.is_rupee(app.config["CURRENCY_SYMBOL"]),
            "theme": theme if theme in ("light", "dark") else None,
            "allow_signup": app.config["ALLOW_SIGNUP"],
            "today": utils.today(),
        }

    @app.url_defaults
    def static_fingerprint(endpoint: str, values: dict) -> None:
        """Add ?v=<mtime> to static URLs so a deploy busts browser caches."""
        if endpoint != "static" or "filename" not in values or "v" in values:
            return
        try:
            path = os.path.join(app.static_folder, values["filename"])
            values["v"] = int(os.stat(path).st_mtime)
        except OSError:
            pass


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def set_headers(response):
        headers = response.headers
        headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=()")
        if request.is_secure:
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # Pages hold private figures: keep them out of shared caches and
        # out of the back button after signing out.
        if request.endpoint != "static":
            headers.setdefault("Cache-Control", "no-store")
        return response


def _register_error_handlers(app: Flask) -> None:
    def render_error(code: int, title: str | None = None, message: str | None = None):
        default_title, default_message = ERROR_MESSAGES.get(code, ERROR_MESSAGES[500])
        return (
            render_template(
                "error.html",
                code=code,
                title=title or default_title,
                message=message or default_message,
            ),
            code,
        )

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        return render_error(
            400,
            "This form expired",
            "For your security the form timed out. Go back, reload the page and try again.",
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        # Unhandled exceptions arrive here too, wrapped as a 500 (Flask has
        # already logged them). Roll back so the error page can still query.
        code = error.code or 500
        if code >= 500:
            db.session.rollback()
        return render_error(code)
