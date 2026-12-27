"""Database models.

Money is stored as an integer number of minor units (paise, cents) so sums
are exact on every database.
"""

import secrets
from datetime import UTC, datetime
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.categories import Category, get_category
from app.extensions import db


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def to_cents(amount: Decimal) -> int:
    """Convert a validated two-decimal amount to minor units."""
    return int((amount * 100).to_integral_value())


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    # What a login session points at. Not the row id: SQLite hands an id out
    # again after its row is deleted, which would let an old cookie sign in
    # as the next person to register. Replacing the token ends every session.
    session_token = db.Column(db.String(64), unique=True, nullable=False, default=new_session_token)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def get_id(self) -> str:
        """The value Flask-Login stores in the session cookie."""
        return self.session_token

    def end_all_sessions(self) -> None:
        self.session_token = new_session_token()

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f"<User {self.username}>"


class Expense(db.Model):
    __tablename__ = "expenses"
    __table_args__ = (db.Index("ix_expenses_user_id_date", "user_id", "date"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    description = db.Column(db.String(120), nullable=False)
    amount_cents = db.Column(db.Integer, nullable=False)
    category = db.Column(db.String(32), nullable=False)
    date = db.Column(db.Date, nullable=False)
    recurring = db.Column(db.Boolean, nullable=False, default=False)
    # True for rows created by "Load sample data", so they can be removed again.
    is_sample = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    @property
    def amount(self) -> Decimal:
        return Decimal(self.amount_cents) / 100

    @property
    def category_info(self) -> Category:
        return get_category(self.category)

    def __repr__(self) -> str:
        return f"<Expense {self.id} {self.date} {self.amount_cents}>"


class Budget(db.Model):
    """A standing monthly spending limit for one category."""

    __tablename__ = "budgets"
    __table_args__ = (
        db.UniqueConstraint("user_id", "category", name="uq_budgets_user_id_category"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category = db.Column(db.String(32), nullable=False)
    limit_cents = db.Column(db.Integer, nullable=False)
    is_sample = db.Column(db.Boolean, nullable=False, default=False)

    def __repr__(self) -> str:
        return f"<Budget {self.category} {self.limit_cents}>"
