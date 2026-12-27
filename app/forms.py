"""WTForms definitions. All forms carry a CSRF token via FlaskForm."""

import re
from datetime import date, timedelta
from decimal import Decimal

from flask_wtf import FlaskForm
from sqlalchemy import select
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    PasswordField,
    RadioField,
    SelectChoice,
    StringField,
)
from wtforms.validators import (
    DataRequired,
    EqualTo,
    InputRequired,
    Length,
    NumberRange,
    Optional,
    StopValidation,
    ValidationError,
)

from app.categories import CATEGORIES
from app.extensions import db
from app.models import User
from app.utils import MIN_YEAR, today

MAX_AMOUNT = Decimal("9999999.99")
USERNAME_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?")
MIN_PASSWORD_LENGTH = 8
# Longer passwords are rejected rather than hashed, to bound the work a
# single request can demand.
MAX_PASSWORD_LENGTH = 128

MONEY_INPUT = {"step": "0.01", "min": "0", "inputmode": "decimal", "autocomplete": "off"}


def strip(value: str | None) -> str | None:
    """Trim whitespace, and drop NUL bytes, which PostgreSQL refuses in text."""
    return value.replace("\x00", "").strip() if value else value


def normalize_username(value: str | None) -> str | None:
    return strip(value).lower() if value else value


def finite(form, field) -> None:
    """Stop at "NaN" and "Infinity", which parse as decimals but aren't amounts."""
    if field.data is not None and not field.data.is_finite():
        raise StopValidation("Enter a number.")


def two_decimals(form, field) -> None:
    """Reject amounts with more precision than the currency has."""
    if field.data is not None and field.data.as_tuple().exponent < -2:
        raise ValidationError("Use at most two decimal places.")


class LoginForm(FlaskForm):
    username = StringField(
        "Username", filters=[normalize_username], validators=[DataRequired(), Length(max=30)]
    )
    password = PasswordField(
        "Password", validators=[DataRequired(), Length(max=MAX_PASSWORD_LENGTH)]
    )
    remember = BooleanField("Keep me signed in")


class SignupForm(FlaskForm):
    username = StringField(
        "Username",
        filters=[normalize_username],
        validators=[
            DataRequired(),
            Length(min=3, max=30, message="Use between 3 and 30 characters."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(
                min=MIN_PASSWORD_LENGTH,
                max=MAX_PASSWORD_LENGTH,
                message=f"Use at least {MIN_PASSWORD_LENGTH} characters.",
            ),
        ],
    )
    confirm_password = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="The passwords don't match.")],
    )

    def validate_username(self, field) -> None:
        if not USERNAME_PATTERN.fullmatch(field.data):
            raise ValidationError(
                "Use letters, numbers, dots, dashes or underscores, "
                "starting and ending with a letter or number."
            )
        taken = db.session.scalar(select(User.id).where(User.username == field.data))
        if taken is not None:
            raise ValidationError("That username is taken.")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField(
        "Current password", validators=[DataRequired(), Length(max=MAX_PASSWORD_LENGTH)]
    )
    new_password = PasswordField(
        "New password",
        validators=[
            DataRequired(),
            Length(
                min=MIN_PASSWORD_LENGTH,
                max=MAX_PASSWORD_LENGTH,
                message=f"Use at least {MIN_PASSWORD_LENGTH} characters.",
            ),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(),
            EqualTo("new_password", message="The passwords don't match."),
        ],
    )


class DeleteAccountForm(FlaskForm):
    password = PasswordField(
        "Password", validators=[DataRequired(), Length(max=MAX_PASSWORD_LENGTH)]
    )


class ExpenseForm(FlaskForm):
    amount = DecimalField(
        "Amount",
        places=2,
        render_kw=MONEY_INPUT | {"min": "0.01", "placeholder": "0.00"},
        validators=[
            InputRequired("Enter an amount."),
            finite,
            NumberRange(
                min=Decimal("0.01"),
                max=MAX_AMOUNT,
                message="Enter an amount between 0.01 and 9,999,999.99.",
            ),
            two_decimals,
        ],
    )
    description = StringField(
        "Description",
        filters=[strip],
        render_kw={"placeholder": "What was it for?", "maxlength": "120"},
        validators=[
            DataRequired("Add a short description."),
            Length(max=120, message="Keep it under 120 characters."),
        ],
    )
    category = RadioField(
        "Category",
        choices=[SelectChoice(value=c.key, label=c.label) for c in CATEGORIES],
        validators=[DataRequired("Pick a category.")],
    )
    date = DateField("Date", validators=[DataRequired("Pick a date.")])
    recurring = BooleanField("Repeats every month")

    def validate_date(self, field) -> None:
        # One day of slack covers visitors whose local date is ahead of the server's.
        if field.data > today() + timedelta(days=1):
            raise ValidationError("The date can't be in the future.")
        if field.data < date(MIN_YEAR, 1, 1):
            raise ValidationError(f"The date can't be before {MIN_YEAR}.")


class BudgetsForm(FlaskForm):
    """One optional monthly limit per category; blank or zero removes it."""


for _category in CATEGORIES:
    setattr(
        BudgetsForm,
        _category.key,
        DecimalField(
            _category.label,
            places=2,
            render_kw=MONEY_INPUT | {"placeholder": "No limit"},
            validators=[
                Optional(),
                finite,
                NumberRange(
                    min=0, max=MAX_AMOUNT, message="Enter an amount from 0 to 9,999,999.99."
                ),
                two_decimals,
            ],
        ),
    )
