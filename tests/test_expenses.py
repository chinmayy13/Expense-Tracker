import csv
import io
from datetime import date, timedelta

from app.models import Expense
from tests.conftest import TODAY, login, make_expense, make_user, post, rows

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

    assert auth_client.get("/expenses?page=99").status_code == 200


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
