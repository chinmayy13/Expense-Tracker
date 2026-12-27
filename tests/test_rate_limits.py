import pytest

from app import create_app
from app.extensions import db, limiter

PROXY = "172.68.0.1"


@pytest.fixture
def limited_client():
    """A client for an app that has rate limits on, behind one shared proxy."""
    apps = []

    def make(header):
        app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "WTF_CSRF_ENABLED": False,
                "RATELIMIT_ENABLED": True,
                "RATELIMIT_STORAGE_URI": "memory://",
                "TRUSTED_PROXIES": 1,
                "CLIENT_IP_HEADER": header,
            }
        )
        apps.append(app)
        with app.app_context():
            db.create_all()
            limiter.reset()
        return app.test_client()

    yield make
    for app in apps:
        with app.app_context():
            limiter.reset()
            db.drop_all()
            db.engine.dispose()


def log_in(client, visitor=None):
    headers = {"X-Forwarded-For": f"{visitor}, {PROXY}"}
    if visitor:
        headers["CF-Connecting-IP"] = visitor
    return client.post(
        "/login", data={"username": "nobody", "password": "wrong"}, headers=headers
    ).status_code


def test_one_visitor_cannot_use_up_the_login_limit_of_another(limited_client):
    client = limited_client("CF-Connecting-IP")
    assert [log_in(client, "198.51.100.1") for _ in range(11)] == [200] * 10 + [429]
    assert log_in(client, "198.51.100.2") == 200


def test_requests_without_the_header_are_still_limited(limited_client):
    client = limited_client("CF-Connecting-IP")
    assert [log_in(client) for _ in range(11)] == [200] * 10 + [429]


def test_the_header_is_ignored_unless_it_is_configured(limited_client):
    # Otherwise a visitor could send a new address with every request.
    client = limited_client("")
    statuses = [log_in(client, f"198.51.100.{n}") for n in range(11)]
    assert statuses == [200] * 10 + [429]
