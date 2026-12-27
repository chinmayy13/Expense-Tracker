from app.extensions import db
from app.models import Budget, Expense, User
from tests.conftest import PASSWORD, autofocused, login, make_expense, make_user, post, rows


def test_pages_require_login(client):
    for path in ("/", "/expenses", "/expenses/new", "/budgets", "/reports", "/account"):
        response = client.get(path)
        assert response.status_code == 302
        assert response.headers["Location"].startswith("/login")


def test_signup_logs_in_and_hashes_password(client, app):
    response = post(
        client,
        "/signup",
        {"username": "  Asha  ", "password": PASSWORD, "confirm_password": PASSWORD},
    )
    assert response.status_code == 302
    assert client.get("/").status_code == 200

    [user] = rows(app, User)
    assert user.username == "asha"  # trimmed and lower-cased
    assert user.password_hash != PASSWORD
    assert user.check_password(PASSWORD)


def test_signup_rejects_bad_input(client, app):
    make_user(app, "asha")
    cases = [
        ({"username": "asha"}, "taken"),
        ({"username": "ASHA"}, "taken"),
        ({"username": "ab"}, "between 3 and 30"),
        ({"username": "has space"}, "letters, numbers"),
        ({"password": "short", "confirm_password": "short"}, "at least 8"),
        ({"confirm_password": "something-else"}, "match"),
    ]
    for overrides, message in cases:
        data = {"username": "newuser", "password": PASSWORD, "confirm_password": PASSWORD}
        response = post(client, "/signup", data | overrides)
        assert response.status_code == 200
        assert message in response.get_data(as_text=True)
    assert len(rows(app, User)) == 1


def test_signup_can_be_disabled(app, client):
    app.config["ALLOW_SIGNUP"] = False
    assert client.get("/signup").status_code == 404
    assert "Create an account" not in client.get("/login").get_data(as_text=True)


def test_login_and_logout(client, user):
    assert login(client, password="wrong-password").status_code == 200
    assert client.get("/").status_code == 302

    # Usernames are case-insensitive.
    assert login(client, username="ASHA").status_code == 302
    assert client.get("/").status_code == 200

    assert client.get("/logout").status_code == 405  # logging out is a POST
    assert post(client, "/logout", token_from="/account").status_code == 302
    assert client.get("/").status_code == 302


def test_login_error_does_not_reveal_which_part_was_wrong(client, user):
    wrong_password = login(client, password="wrong-password").get_data(as_text=True)
    wrong_user = login(client, username="nobody").get_data(as_text=True)
    message = "That username and password don&#39;t match."
    assert message in wrong_password
    assert message in wrong_user


def test_login_only_redirects_to_this_site(client, user):
    data = {"username": "asha", "password": PASSWORD}
    for target in ("https://evil.example/", "//evil.example/", "/\\evil.example", "evil"):
        response = post(client, "/login", data | {"next": target})
        assert response.headers["Location"] == "/"
        post(client, "/logout", token_from="/account")

    response = post(client, "/login", data | {"next": "/budgets"})
    assert response.headers["Location"] == "/budgets"


def test_posts_need_a_csrf_token(client, user):
    response = client.post("/login", data={"username": "asha", "password": PASSWORD})
    assert response.status_code == 400
    assert "This form expired" in response.get_data(as_text=True)


def test_change_password(auth_client, app, user):
    form = {"new_password": "a-brand-new-password", "confirm_password": "a-brand-new-password"}
    response = post(
        auth_client,
        "/account/password",
        form | {"current_password": "not-my-password"},
        token_from="/account",
    )
    assert response.status_code == 400
    assert rows(app, User)[0].check_password(PASSWORD)

    response = post(
        auth_client,
        "/account/password",
        form | {"current_password": PASSWORD},
        token_from="/account",
    )
    assert response.status_code == 302
    assert rows(app, User)[0].check_password("a-brand-new-password")


def test_change_password_signs_out_other_devices(app, user):
    here, elsewhere = app.test_client(), app.test_client()
    login(here)
    login(elsewhere)
    assert elsewhere.get("/").status_code == 200

    form = {
        "current_password": PASSWORD,
        "new_password": "a-brand-new-password",
        "confirm_password": "a-brand-new-password",
    }
    assert post(here, "/account/password", form, token_from="/account").status_code == 302

    assert here.get("/").status_code == 200  # the device that changed it stays in
    assert elsewhere.get("/").status_code == 302  # every other one is signed out
    assert login(elsewhere, password="a-brand-new-password").status_code == 302


def test_deleted_accounts_session_does_not_reach_the_next_signup(app):
    """SQLite reuses the id of a deleted row; the session must not follow it."""
    signup = {"password": PASSWORD, "confirm_password": PASSWORD}
    first = app.test_client()
    post(first, "/signup", signup | {"username": "mallory"})
    stolen = first.get_cookie("session").value
    assert post(first, "/account/delete", {"password": PASSWORD}, token_from="/account")

    second = app.test_client()
    post(second, "/signup", signup | {"username": "victim"})
    assert [u.username for u in rows(app, User)] == ["victim"]

    replay = app.test_client()
    replay.set_cookie("session", stolen)
    response = replay.get("/account")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login")


def test_session_does_not_identify_the_user_by_row_id(app, user):
    assert rows(app, User)[0].get_id() != str(user)
    assert len(rows(app, User)[0].get_id()) >= 32


def test_rejected_account_forms_say_so(auth_client):
    wrong = post(auth_client, "/account/delete", {"password": "nope"}, token_from="/account")
    html = wrong.get_data(as_text=True)
    assert "Account not deleted." in html  # a toast, visible wherever the page is scrolled
    assert "That isn&#39;t your password." in html
    assert autofocused(html) == ["password"]  # focus goes to the rejected field

    form = {"current_password": "nope", "new_password": "x" * 12, "confirm_password": "x" * 12}
    wrong = post(auth_client, "/account/password", form, token_from="/account")
    html = wrong.get_data(as_text=True)
    assert wrong.status_code == 400
    assert "Password not changed." in html
    assert autofocused(html) == ["current_password"]


def test_rejected_signup_focuses_the_field_with_the_error(client):
    assert autofocused(client.get("/signup").get_data(as_text=True)) == ["username"]
    assert autofocused(client.get("/login").get_data(as_text=True)) == ["username"]

    form = {"username": "newcomer", "password": PASSWORD, "confirm_password": "something-else"}
    html = post(client, "/signup", form).get_data(as_text=True)
    assert autofocused(html) == ["confirm_password"]

    form = {"username": "newcomer", "password": "short", "confirm_password": "short"}
    html = post(client, "/signup", form).get_data(as_text=True)
    assert autofocused(html) == ["password"]


def test_delete_account_removes_only_that_users_data(auth_client, app, user):
    other = make_user(app, "ravi")
    make_expense(app, user)
    make_expense(app, other)
    with app.app_context():
        db.session.add(Budget(user_id=user, category="food", limit_cents=100))
        db.session.commit()

    wrong = post(auth_client, "/account/delete", {"password": "nope"}, token_from="/account")
    assert wrong.status_code == 400
    assert len(rows(app, User)) == 2

    response = post(auth_client, "/account/delete", {"password": PASSWORD}, token_from="/account")
    assert response.status_code == 302
    assert [u.id for u in rows(app, User)] == [other]
    assert [e.user_id for e in rows(app, Expense)] == [other]
    assert rows(app, Budget) == []
    assert auth_client.get("/").status_code == 302


def test_security_headers(client):
    headers = client.get("/login").headers
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in headers  # plain HTTP

    secure = client.get("/login", base_url="https://localhost").headers
    assert "max-age" in secure["Strict-Transport-Security"]
    assert "Secure" in secure["Set-Cookie"]


def test_health_check(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_data(as_text=True) == "ok"


def test_unknown_page_is_a_styled_404(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert "Page not found" in response.get_data(as_text=True)
