from datetime import date

from app import stats
from app.extensions import db
from app.models import Budget, Expense
from app.utils import Month
from tests.conftest import TODAY, make_expense, make_user, post, rows


def budget_limits(app, user_id):
    with app.app_context():
        return stats.budget_limits(user_id)


def test_dashboard_totals_and_comparison(auth_client, app, user):
    make_expense(
        app,
        user,
        amount_cents=300000,
        day=date(2026, 3, 1),
        category="housing",
        description="Rent",
        recurring=True,
    )
    make_expense(app, user, amount_cents=60000, day=date(2026, 3, 10))
    # February: only the part up to the 18th counts against March so far.
    make_expense(app, user, amount_cents=200000, day=date(2026, 2, 5))
    make_expense(app, user, amount_cents=999900, day=date(2026, 2, 25))

    html = auth_client.get("/").get_data(as_text=True)
    assert "March 2026" in html
    assert "₹3,600" in html  # total so far
    assert "80% more" in html  # 3,600 against 2,000
    assert "Feb 1–18" in html
    assert "₹200" in html  # daily average over 18 days
    assert "83% of the month" in html  # recurring share


def test_dashboard_past_month_compares_whole_months(auth_client, app, user):
    make_expense(app, user, amount_cents=100000, day=date(2026, 2, 25))
    make_expense(app, user, amount_cents=400000, day=date(2026, 1, 30))

    html = auth_client.get("/?month=2026-02").get_data(as_text=True)
    assert "February 2026" in html
    assert "75% less" in html
    assert "than January" in html


def test_dashboard_on_the_first_of_the_month(auth_client, app, user, monkeypatch):
    first = date(2026, 3, 1)
    for module in ("app.utils", "app.main", "app.forms"):
        monkeypatch.setattr(f"{module}.today", lambda: first)
    make_expense(app, user, amount_cents=50000, day=first)
    make_expense(app, user, amount_cents=20000, day=date(2026, 2, 1))
    make_expense(app, user, amount_cents=99900, day=date(2026, 2, 2))  # not compared

    html = auth_client.get("/").get_data(as_text=True)
    assert "150% more" in html
    assert "than Feb 1 " in html
    assert "Feb 1–1" not in html


def test_dashboard_never_shows_a_future_month(auth_client, app, user):
    make_expense(app, user)
    html = auth_client.get("/?month=2031-01").get_data(as_text=True)
    assert "March 2026" in html


def test_empty_states(auth_client, app, user):
    assert "Nothing tracked yet" in auth_client.get("/").get_data(as_text=True)
    assert "Nothing tracked yet" in auth_client.get("/expenses").get_data(as_text=True)
    assert "No spending in this period" in auth_client.get("/reports").get_data(as_text=True)

    make_expense(app, user, day=date(2026, 1, 3))
    assert "No expenses in March 2026" in auth_client.get("/").get_data(as_text=True)


def test_budgets_save_update_and_remove(auth_client, app, user):
    response = post(auth_client, "/budgets", {"food": "5000", "transport": "1200.50"})
    assert response.status_code == 302
    assert budget_limits(app, user) == {"food": 500000, "transport": 120050}

    # Changing one, blanking another and zeroing a third.
    post(auth_client, "/budgets", {"food": "6000", "transport": "", "health": "0"})
    assert budget_limits(app, user) == {"food": 600000}

    invalid = post(auth_client, "/budgets", {"food": "-1"})
    assert invalid.status_code == 400
    assert budget_limits(app, user) == {"food": 600000}


def test_budgets_are_per_user(auth_client, app, user):
    other = make_user(app, "ravi")
    with app.app_context():
        db.session.add(Budget(user_id=other, category="food", limit_cents=100))
        db.session.commit()
    post(auth_client, "/budgets", {"food": "50"})
    assert budget_limits(app, other) == {"food": 100}
    assert budget_limits(app, user) == {"food": 5000}


def test_budget_states(auth_client, app, user):
    assert stats.budget_state(0, 100) == "ok"
    assert stats.budget_state(79, 100) == "ok"
    assert stats.budget_state(80, 100) == "near"
    assert stats.budget_state(100, 100) == "near"
    assert stats.budget_state(101, 100) == "over"

    post(auth_client, "/budgets", {"food": "100", "transport": "100"})
    make_expense(app, user, amount_cents=15000, category="food")
    make_expense(app, user, amount_cents=2000, category="transport")
    html = auth_client.get("/budgets").get_data(as_text=True)
    assert "₹50 over" in html
    assert "1 category over" in html
    assert "Close to limit" in html  # 170 of 200 overall


def test_reports(auth_client, app, user):
    make_expense(app, user, amount_cents=100000, day=date(2026, 3, 2))
    make_expense(app, user, amount_cents=50000, day=date(2026, 1, 15), category="transport")
    make_expense(app, user, amount_cents=999900, day=date(2025, 8, 1))  # outside six months

    html = auth_client.get("/reports").get_data(as_text=True)
    assert "Last 6 months" in html
    assert "₹1,500" in html
    assert "₹9,999" not in html
    assert "67%" in html and "33%" in html

    # Averaged over every month since the first expense, which predates the range.
    assert "over 6 months" in html

    year = auth_client.get("/reports?months=12").get_data(as_text=True)
    assert "₹11,499" in year
    assert "Last 6 months" in auth_client.get("/reports?months=7").get_data(as_text=True)


def test_monthly_totals_fill_gaps_with_zero(app, user):
    make_expense(app, user, amount_cents=100, day=date(2026, 1, 31))
    make_expense(app, user, amount_cents=200, day=date(2026, 3, 1))
    make_expense(app, user, amount_cents=300, day=date(2026, 3, 31))
    months = [Month(2025, 12), Month(2026, 1), Month(2026, 2), Month(2026, 3)]
    with app.app_context():
        assert stats.monthly_totals(user, months) == [(0, 0), (100, 1), (0, 0), (500, 2)]


def test_sample_data_round_trip(auth_client, app, user):
    mine = make_expense(app, user, description="Really mine")

    response = post(auth_client, "/sample-data", token_from="/account")
    assert response.status_code == 302
    expenses = rows(app, Expense)
    assert len(expenses) > 50
    assert max(e.date for e in expenses) <= TODAY
    assert budget_limits(app, user)

    # Loading twice doesn't duplicate anything.
    post(auth_client, "/sample-data", token_from="/account")
    assert len(rows(app, Expense)) == len(expenses)

    # A budget the user changes survives the clean-up.
    post(auth_client, "/budgets", {"food": "777"})
    post(auth_client, "/sample-data/clear", token_from="/account")
    assert [e.id for e in rows(app, Expense)] == [mine]
    assert budget_limits(app, user) == {"food": 77700}
