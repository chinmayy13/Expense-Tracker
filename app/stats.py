"""Read-only spending queries. Every function is scoped to one user."""

from __future__ import annotations

from datetime import date

from sqlalchemy import extract, func, select

from app.categories import CATEGORIES
from app.extensions import db
from app.models import Budget, Expense
from app.utils import Month


def _total(*criteria) -> int:
    query = select(func.coalesce(func.sum(Expense.amount_cents), 0)).where(*criteria)
    return int(db.session.scalar(query))


def _in_range(user_id: int, start: date, end: date) -> tuple:
    """Filter for a user's expenses dated from `start` up to, not including, `end`."""
    return (Expense.user_id == user_id, Expense.date >= start, Expense.date < end)


def total_between(user_id: int, start: date, end: date) -> int:
    return _total(*_in_range(user_id, start, end))


def recurring_between(user_id: int, start: date, end: date) -> int:
    return _total(*_in_range(user_id, start, end), Expense.recurring.is_(True))


def count_between(user_id: int, start: date, end: date) -> int:
    query = select(func.count(Expense.id)).where(*_in_range(user_id, start, end))
    return int(db.session.scalar(query))


def daily_totals(user_id: int, month: Month) -> list[int]:
    """Spend for each day of `month`; index 0 is the 1st."""
    query = (
        select(Expense.date, func.sum(Expense.amount_cents))
        .where(*_in_range(user_id, month.first_day, month.end))
        .group_by(Expense.date)
    )
    totals = [0] * month.days
    for day, cents in db.session.execute(query):
        totals[day.day - 1] = int(cents)
    return totals


def category_totals(user_id: int, start: date, end: date) -> dict[str, int]:
    """Spend per category key. Keys with no spend are absent."""
    query = (
        select(Expense.category, func.sum(Expense.amount_cents))
        .where(*_in_range(user_id, start, end))
        .group_by(Expense.category)
    )
    return {key: int(cents) for key, cents in db.session.execute(query)}


def monthly_totals(user_id: int, months: list[Month]) -> list[tuple[int, int]]:
    """(spend, number of expenses) for each of `months`, which must be consecutive."""
    if not months:
        return []
    year = extract("year", Expense.date)
    month = extract("month", Expense.date)
    query = (
        select(year, month, func.sum(Expense.amount_cents), func.count(Expense.id))
        .where(*_in_range(user_id, months[0].first_day, months[-1].end))
        .group_by(year, month)
    )
    found = {
        Month(int(y), int(m)): (int(cents), int(count))
        for y, m, cents, count in db.session.execute(query)
    }
    return [found.get(m, (0, 0)) for m in months]


def largest_expense(user_id: int, start: date, end: date) -> Expense | None:
    query = (
        select(Expense)
        .where(*_in_range(user_id, start, end))
        .order_by(Expense.amount_cents.desc(), Expense.date.desc(), Expense.id.desc())
        .limit(1)
    )
    return db.session.scalar(query)


def top_expenses(user_id: int, start: date, end: date, limit: int = 5) -> list[Expense]:
    query = (
        select(Expense)
        .where(*_in_range(user_id, start, end))
        .order_by(Expense.amount_cents.desc(), Expense.date.desc(), Expense.id.desc())
        .limit(limit)
    )
    return list(db.session.scalars(query))


def recent_expenses(user_id: int, start: date, end: date, limit: int = 6) -> list[Expense]:
    query = (
        select(Expense)
        .where(*_in_range(user_id, start, end))
        .order_by(Expense.date.desc(), Expense.id.desc())
        .limit(limit)
    )
    return list(db.session.scalars(query))


def first_expense_date(user_id: int) -> date | None:
    return db.session.scalar(select(func.min(Expense.date)).where(Expense.user_id == user_id))


def has_sample_data(user_id: int) -> bool:
    query = select(Expense.id).where(Expense.user_id == user_id, Expense.is_sample.is_(True))
    return db.session.scalar(query.limit(1)) is not None


def has_expenses(user_id: int) -> bool:
    query = select(Expense.id).where(Expense.user_id == user_id)
    return db.session.scalar(query.limit(1)) is not None


# --- Budgets ---------------------------------------------------------------


def budget_limits(user_id: int) -> dict[str, int]:
    query = select(Budget.category, Budget.limit_cents).where(Budget.user_id == user_id)
    return {key: int(cents) for key, cents in db.session.execute(query)}


def budget_state(spent: int, limit: int) -> str:
    """ "ok", "near" (80% or more used) or "over"."""
    if spent > limit:
        return "over"
    if spent * 100 >= limit * 80:
        return "near"
    return "ok"


def budget_rows(limits: dict[str, int], spent_by_category: dict[str, int]) -> list[dict]:
    """One row per budgeted category, in category order."""
    rows = []
    for category in CATEGORIES:
        limit = limits.get(category.key)
        if not limit:
            continue
        spent = spent_by_category.get(category.key, 0)
        rows.append(
            {
                "category": category,
                "limit": limit,
                "spent": spent,
                "left": limit - spent,
                "state": budget_state(spent, limit),
            }
        )
    return rows


def budget_summary(rows: list[dict]) -> dict | None:
    """Totals across all budgeted categories, or None when there are none."""
    if not rows:
        return None
    limit = sum(row["limit"] for row in rows)
    spent = sum(row["spent"] for row in rows)
    return {
        "limit": limit,
        "spent": spent,
        "left": limit - spent,
        "state": budget_state(spent, limit),
        "over_count": sum(1 for row in rows if row["state"] == "over"),
    }
