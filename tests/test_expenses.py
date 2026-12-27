import csv
import io
from datetime import date, timedelta

from app.models import Expense
from tests.conftest import TODAY, autofocused, login, make_expense, make_user, post, rows

VALID = {
    "amount": "249.50",
    "description": "Dinner",
    "category": "food",
    "date": TODAY.isoformat(),
}


def test_add_expense(auth_client, app, user):
    response = post(auth_client, "/expenses/new", VALID | {"recurring": "y"})
    assert response.status_code == 302
    assert response.headers["Location"] == "/expenses?month=2026-03"

    [expense] = rows(app, Expense)
    assert expense.user_id == user
    assert expense.amount_cents == 24950
    assert expense.description == "Dinner"
    assert expense.recurring is True
    assert expense.is_sample is False


def test_add_another_keeps_the_category(auth_client):
    response = post(auth_client, "/expenses/new", VALID | {"add_another": "1"})
    assert response.headers["Location"] == "/expenses/new?category=food"


def test_add_expense_validation(auth_client, app):
    cases = [
        ({"amount": "0"}, "between 0.01"),
        ({"amount": "-5"}, "between 0.01"),
        ({"amount": "1.005"}, "two decimal places"),
        ({"amount": "abc"}, "Not a valid decimal value"),
        ({"amount": "99999999"}, "between 0.01"),
        ({"description": "   "}, "short description"),
        ({"description": "x" * 121}, "under 120"),
        ({"category": "yachts"}, "Not a valid choice"),
        ({"date": (TODAY + timedelta(days=2)).isoformat()}, "in the future"),
        ({"date": "1999-12-31"}, "before 2000"),
        ({"date": "3444-03-12"}, "in the future"),
    ]
    for overrides, message in cases:
        response = post(auth_client, "/expenses/new", VALID | overrides)
        assert response.status_code == 400, overrides
        assert message in response.get_data(as_text=True), overrides
    assert rows(app, Expense) == []


def test_list_shows_only_my_expenses(auth_client, app, user):
    other = make_user(app, "ravi")
    make_expense(app, user, description="My coffee")
    make_expense(app, other, description="Their secret")

    html = auth_client.get("/expenses?month=all").get_data(as_text=True)
    assert "My coffee" in html
    assert "Their secret" not in html

    dashboard = auth_client.get("/").get_data(as_text=True)
    assert "Their secret" not in dashboard


def test_cannot_view_edit_or_delete_someone_elses_expense(auth_client, app, user):
    other = make_user(app, "ravi")
    theirs = make_expense(app, other, description="Their secret")

    assert auth_client.get(f"/expenses/{theirs}/edit").status_code == 404
    edit = post(auth_client, f"/expenses/{theirs}/edit", VALID, token_from="/expenses/new")
    assert edit.status_code == 404
    delete = post(auth_client, f"/expenses/{theirs}/delete", token_from="/expenses/new")
    assert delete.status_code == 404

    [unchanged] = rows(app, Expense)
    assert unchanged.description == "Their secret"


def test_edit_expense(auth_client, app, user):
    expense_id = make_expense(app, user, is_sample=True)
    response = post(
        auth_client,
        f"/expenses/{expense_id}/edit",
        VALID | {"amount": "12", "category": "transport", "next": "/expenses?month=all"},
    )
    assert response.headers["Location"] == "/expenses?month=all"

    [expense] = rows(app, Expense)
    assert expense.amount_cents == 1200
    assert expense.category == "transport"
    assert expense.recurring is False
    assert expense.is_sample is False  # an edited row is no longer sample data


def test_delete_expense(auth_client, app, user):
    expense_id = make_expense(app, user)
    assert auth_client.get(f"/expenses/{expense_id}/delete").status_code == 405
    response = post(auth_client, f"/expenses/{expense_id}/delete", token_from="/expenses/new")
    assert response.status_code == 302
    assert rows(app, Expense) == []


def test_filters(auth_client, app, user):
    make_expense(app, user, description="March lunch", category="food")
    make_expense(app, user, description="March cab", category="transport")
    make_expense(app, user, description="February lunch", day=date(2026, 2, 10))
    make_expense(app, user, description="100% cotton shirt", category="shopping")

    def listed(query):
        html = auth_client.get("/expenses" + query).get_data(as_text=True)
        names = ("March lunch", "March cab", "February lunch", "100% cotton shirt")
        return {name for name in names if name in html}

    assert listed("") == {"March lunch", "March cab", "100% cotton shirt"}  # this month
    assert listed("?month=2026-02") == {"February lunch"}
    assert listed("?month=all") == {
        "March lunch",
        "March cab",
        "February lunch",
        "100% cotton shirt",
    }
    assert listed("?month=all&category=transport") == {"March cab"}
    assert listed("?month=all&q=LUNCH") == {"March lunch", "February lunch"}
    # "%" is searched for literally, not treated as a wildcard.
    assert listed("?month=all&q=100%25") == {"100% cotton shirt"}
    assert listed("?month=all&q=%25") == {"100% cotton shirt"}
    assert listed("?month=nonsense&category=nonsense") == {
        "March lunch",
        "March cab",
        "100% cotton shirt",
    }


def test_pagination(auth_client, app, user):
    for index in range(55):
        make_expense(app, user, description=f"Item {index:02d}")

    first = auth_client.get("/expenses").get_data(as_text=True)
    assert "Page 1 of 2" in first
    assert first.count('class="ledger-row"') == 50

    second = auth_client.get("/expenses?page=2").get_data(as_text=True)
    assert second.count('class="ledger-row"') == 5
    # The day's total covers all 55 expenses even though the day spans two pages.
    assert "₹5,500.00" in second

    # A page past the end goes to the last page that exists, keeping filters.
    for beyond in ("99", "99999999999999999999999"):
        response = auth_client.get(f"/expenses?page={beyond}&category=food")
        assert response.status_code == 302
        assert response.headers["Location"] == "/expenses?page=2&category=food&month=2026-03"
    assert auth_client.get("/expenses?page=0").status_code == 200
    assert auth_client.get("/expenses?page=abc").status_code == 200


def test_deleting_the_last_row_of_a_page_lands_on_a_page_with_rows(auth_client, app, user):
    ids = [make_expense(app, user, description=f"Item {i:02d}") for i in range(51)]
    delete = post(
        auth_client,
        f"/expenses/{ids[0]}/delete",
        {"next": "/expenses?page=2"},
        token_from="/expenses/new",
    )
    assert delete.headers["Location"] == "/expenses?page=2"
    html = auth_client.get("/expenses?page=2", follow_redirects=True).get_data(as_text=True)
    assert html.count('class="ledger-row"') == 50


def test_oversized_ids_are_not_found(auth_client):
    for path in ("/expenses/2147483648/edit", "/expenses/99999999999999999999999/edit"):
        assert auth_client.get(path).status_code == 404
    response = post(
        auth_client, "/expenses/99999999999999999999999/delete", token_from="/expenses/new"
    )
    assert response.status_code == 404


def test_amounts_that_are_not_numbers_are_rejected(auth_client, app):
    for amount in ("NaN", "Infinity", "-Infinity", "sNaN"):
        response = post(auth_client, "/expenses/new", VALID | {"amount": amount})
        assert response.status_code == 400
        assert "Enter a number." in response.get_data(as_text=True)
        assert post(auth_client, "/budgets", {"food": amount}).status_code == 400
    assert rows(app, Expense) == []


def test_search_ignores_case_beyond_ascii(auth_client, app, user):
    make_expense(app, user, description="Épicerie du coin")
    make_expense(app, user, description="ОБЕД")
    for query in ("épicerie", "ÉPICERIE", "обед"):
        html = auth_client.get("/expenses", query_string={"q": query}).get_data(as_text=True)
        assert html.count('class="ledger-row"') == 1, query
    # Folding, not just lower-casing: a capital sigma matches in mid-word,
    # and a dotted capital I matches a plain i.
    make_expense(app, user, description="ΚΩΣΤΑΣ ΤΑΒΕΡΝΑ")
    make_expense(app, user, description="İstanbul ferry")
    for query in ("ΚΩΣ", "κωσ", "istanbul"):
        html = auth_client.get("/expenses", query_string={"q": query}).get_data(as_text=True)
        assert html.count('class="ledger-row"') == 1, query


def test_nul_bytes_are_dropped(auth_client, app):
    """PostgreSQL refuses a NUL byte in text, so none may reach the database."""
    post(auth_client, "/expenses/new", VALID | {"description": "Caf\x00e"})
    assert [e.description for e in rows(app, Expense)] == ["Cafe"]

    response = auth_client.get("/expenses", query_string={"q": "ca\x00fe"})
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'value="cafe"' in html
    assert html.count('class="ledger-row"') == 1


def test_month_filter_always_offers_the_month_shown(auth_client, app, user):
    make_expense(app, user, day=date(2001, 5, 9), description="Ancient")
    html = auth_client.get("/expenses?month=2001-05").get_data(as_text=True)
    assert "Ancient" in html
    assert '<option value="2001-05" selected>' in html
    # It is offered from any other month too, however far back it is.
    assert '<option value="2001-05">' in auth_client.get("/expenses").get_data(as_text=True)


def test_rejected_expense_form_focuses_the_first_error(auth_client):
    response = post(auth_client, "/expenses/new", VALID | {"date": "2031-01-01"})
    html = response.get_data(as_text=True)
    assert "Not saved." in html
    assert autofocused(html) == ["date"]
    assert 'aria-describedby="date-error"' in html
    # An untouched form starts in the amount field.
    assert autofocused(auth_client.get("/expenses/new").get_data(as_text=True)) == ["amount"]

    response = post(auth_client, "/expenses/new", VALID | {"amount": "0"})
    assert autofocused(response.get_data(as_text=True)) == ["amount"]


def test_rejected_budgets_form_says_so(auth_client):
    response = post(auth_client, "/budgets", {"food": "8000", "transport": "1.234"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "Budgets not saved." in html
    assert autofocused(html) == ["transport"]
    assert autofocused(auth_client.get("/budgets").get_data(as_text=True)) == []


def test_export_csv(auth_client, app, user):
    other = make_user(app, "ravi")
    make_expense(
        app, user, amount_cents=123456, description="Rent", category="housing", recurring=True
    )
    make_expense(app, user, description="=SUM(A1:A9)", day=date(2026, 2, 1))
    make_expense(app, other, description="Their secret")

    response = auth_client.get("/expenses/export.csv?month=all")
    assert response.mimetype == "text/csv"
    assert 'filename="expenses-all.csv"' in response.headers["Content-Disposition"]

    text = response.get_data(as_text=True).lstrip("\ufeff")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["Date", "Description", "Category", "Amount", "Recurring"]
    # A leading "=" is neutralised so spreadsheets don't run it as a formula.
    assert rows[1] == ["2026-02-01", "'=SUM(A1:A9)", "Food & dining", "100.00", "no"]
    assert rows[2] == ["2026-03-18", "Rent", "Housing", "1234.56", "yes"]
    assert len(rows) == 3

    month = auth_client.get("/expenses/export.csv?month=2026-02").get_data(as_text=True)
    assert "Rent" not in month


def test_descriptions_are_escaped(auth_client, app, user):
    make_expense(app, user, description="<script>alert(1)</script>")
    for path in ("/", "/expenses", "/reports"):
        html = auth_client.get(path).get_data(as_text=True)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_second_user_sees_their_own_data(client, app, user):
    make_user(app, "ravi")
    make_expense(app, user, description="Asha only")
    login(client, username="ravi")
    html = client.get("/expenses?month=all").get_data(as_text=True)
    assert "Asha only" not in html
    assert "Nothing tracked yet" in html
