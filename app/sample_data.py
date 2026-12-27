"""Generate realistic sample expenses so a new account has something to show."""

from __future__ import annotations

import random
from datetime import date, timedelta

from flask import current_app
from sqlalchemy import delete, select

from app.extensions import db
from app.models import Budget, Expense
from app.utils import Month, is_rupee

SAMPLE_DAYS = 100

# (day of month, description, category, amount in rupees)
MONTHLY = (
    (1, "Rent", "housing", 16000),
    (3, "Internet", "bills", 799),
    (5, "Mobile recharge", "bills", 349),
    (7, "Gym membership", "health", 1200),
    (9, "Streaming subscription", "entertainment", 649),
    (12, "Electricity bill", "bills", 1420),
    (15, "Music subscription", "entertainment", 119),
)

# (chance per day, description, category, lowest amount, highest amount)
OCCASIONAL = (
    (0.45, "Lunch", "food", 100, 260),
    (0.30, "Coffee", "food", 60, 180),
    (0.10, "Dinner out", "food", 400, 1200),
    (0.14, "Groceries", "food", 300, 1100),
    (0.26, "Metro card top-up", "transport", 100, 300),
    (0.10, "Cab ride", "transport", 120, 480),
    (0.03, "Fuel", "transport", 500, 1200),
    (0.045, "Clothes", "shopping", 600, 2400),
    (0.06, "Online order", "shopping", 200, 1500),
    (0.03, "Books", "shopping", 250, 700),
    (0.05, "Movie tickets", "entertainment", 250, 600),
    (0.03, "Pharmacy", "health", 120, 600),
    (0.02, "Gift", "other", 400, 1500),
    (0.03, "Haircut", "other", 150, 400),
)

BUDGETS = {
    "food": 12000,
    "transport": 4000,
    "housing": 16000,
    "bills": 3000,
    "shopping": 5000,
    "entertainment": 2000,
    "health": 2500,
}


def _scale() -> float:
    """Amounts are written in rupees; shrink them for other currencies."""
    return 1.0 if is_rupee(current_app.config["CURRENCY_SYMBOL"]) else 0.05


def _cents(rupees: float, scale: float) -> int:
    return max(100, round(rupees * scale) * 100)


def load_sample_data(user_id: int, today: date) -> int:
    """Add sample expenses and budgets for `user_id`; return the number of expenses."""
    rng = random.Random(user_id)
    scale = _scale()
    expenses = []

    def add(day: date, description: str, category: str, rupees: float, recurring=False):
        expenses.append(
            Expense(
                user_id=user_id,
                description=description,
                category=category,
                amount_cents=_cents(rupees, scale),
                date=day,
                recurring=recurring,
                is_sample=True,
            )
        )

    start = today - timedelta(days=SAMPLE_DAYS - 1)
    month = Month.of(start)
    while month.first_day <= today:
        for day_number, description, category, rupees in MONTHLY:
            day = month.day(day_number)
            if start <= day <= today:
                # Bills vary a little month to month; rent does not.
                wobble = 1.0 if category == "housing" else rng.uniform(0.92, 1.1)
                add(day, description, category, rupees * wobble, recurring=True)
        month = month.next()

    for offset in range(SAMPLE_DAYS):
        day = start + timedelta(days=offset)
        weekend = day.weekday() >= 5
        for chance, description, category, low, high in OCCASIONAL:
            if weekend and description in ("Dinner out", "Movie tickets", "Clothes"):
                chance *= 2
            if weekend and description in ("Lunch", "Metro card top-up"):
                chance *= 0.5
            if rng.random() < chance:
                add(day, description, category, rng.randint(low // 10, high // 10) * 10)

    db.session.add_all(expenses)

    budgeted = set(db.session.scalars(select(Budget.category).where(Budget.user_id == user_id)))
    for category, rupees in BUDGETS.items():
        if category not in budgeted:
            db.session.add(
                Budget(
                    user_id=user_id,
                    category=category,
                    limit_cents=_cents(rupees, scale),
                    is_sample=True,
                )
            )

    db.session.commit()
    return len(expenses)


def clear_sample_data(user_id: int) -> int:
    """Delete sample expenses and untouched sample budgets; return expenses removed."""
    removed = db.session.execute(
        delete(Expense).where(Expense.user_id == user_id, Expense.is_sample.is_(True))
    ).rowcount
    db.session.execute(delete(Budget).where(Budget.user_id == user_id, Budget.is_sample.is_(True)))
    db.session.commit()
    return removed
