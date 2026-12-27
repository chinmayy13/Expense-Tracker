import re
from datetime import date

import pytest
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import Expense, User

PASSWORD = "correct-horse-battery"
TODAY = date(2026, 3, 18)


@pytest.fixture
def app(monkeypatch):
    # A fixed "today" keeps month arithmetic in the tests deterministic.
    monkeypatch.setattr("app.utils.today", lambda: TODAY)
    monkeypatch.setattr("app.main.today", lambda: TODAY)
    monkeypatch.setattr("app.forms.today", lambda: TODAY)

    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "RATELIMIT_ENABLED": False,
            "TRUSTED_PROXIES": 0,
        }
    )
    # No app context is left open while a test runs: each request then gets
    # its own, as in production, so a missing commit can't hide in a shared
    # session.
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.drop_all()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def ctx(app):
    """An app context, for unit tests that call helpers directly."""
    with app.app_context():
        yield


def csrf_token(client, path="/login"):
    """Fetch a page and pull the CSRF token out of its form."""
    html = client.get(path).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"no CSRF token on {path}"
    return match.group(1)


def autofocused(html) -> list:
    """The ids of the controls that ask for focus, in page order."""
    tags = re.findall(r"<(?:input|select|textarea)\b[^>]*\bautofocus\b[^>]*>", html)
    return [re.search(r'\bid="([^"]+)"', tag).group(1) for tag in tags]


def post(client, path, data=None, token_from=None, **kwargs):
    """POST a form with a valid CSRF token."""
    data = dict(data or {})
    data["csrf_token"] = csrf_token(client, token_from or path)
    return client.post(path, data=data, **kwargs)


def make_user(app, username="asha", password=PASSWORD) -> int:
    with app.app_context():
        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user.id


def make_expense(
    app, user_id, amount_cents=10000, day=TODAY, category="food", description="Lunch", **kw
) -> int:
    with app.app_context():
        expense = Expense(
            user_id=user_id,
            amount_cents=amount_cents,
            date=day,
            category=category,
            description=description,
            **kw,
        )
        db.session.add(expense)
        db.session.commit()
        return expense.id


def rows(app, model) -> list:
    """Every row of `model`, oldest first, read in a fresh session."""
    with app.app_context():
        return list(db.session.scalars(select(model).order_by(model.id)))


def login(client, username="asha", password=PASSWORD):
    return post(client, "/login", {"username": username, "password": password})


@pytest.fixture
def user(app) -> int:
    """The id of a signed-up user."""
    return make_user(app)


@pytest.fixture
def auth_client(client, user):
    response = login(client)
    assert response.status_code == 302
    return client
