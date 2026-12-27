"""Small helpers: dates, months, money formatting and safe redirects."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from flask import current_app, request

MIN_YEAR = 2000
MAX_YEAR = 2100


def today() -> date:
    """Today's date in the configured APP_TIMEZONE."""
    return datetime.now(current_app.config["TIMEZONE"]).date()


@dataclass(frozen=True, order=True)
class Month:
    """A calendar month, used for navigation and date ranges."""

    year: int
    month: int

    @classmethod
    def of(cls, day: date) -> Month:
        return cls(day.year, day.month)

    @classmethod
    def parse(cls, value: str | None) -> Month | None:
        """Parse "YYYY-MM"; return None for anything else."""
        try:
            year_text, month_text = (value or "").split("-")
            year, month = int(year_text), int(month_text)
        except ValueError:
            return None
        if not (MIN_YEAR <= year <= MAX_YEAR and 1 <= month <= 12):
            return None
        return cls(year, month)

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def first_day(self) -> date:
        return date(self.year, self.month, 1)

    @property
    def days(self) -> int:
        return calendar.monthrange(self.year, self.month)[1]

    @property
    def last_day(self) -> date:
        return date(self.year, self.month, self.days)

    @property
    def end(self) -> date:
        """The first day of the following month (an exclusive upper bound)."""
        return self.next().first_day

    @property
    def name(self) -> str:
        return calendar.month_name[self.month]

    @property
    def short_name(self) -> str:
        return calendar.month_abbr[self.month]

    @property
    def label(self) -> str:
        return f"{self.name} {self.year}"

    def shift(self, months: int) -> Month:
        index = self.year * 12 + (self.month - 1) + months
        return Month(index // 12, index % 12 + 1)

    def prev(self) -> Month:
        return self.shift(-1)

    def next(self) -> Month:
        return self.shift(1)

    def day(self, number: int) -> date:
        """The given day of this month, clamped to the month's length."""
        return date(self.year, self.month, min(number, self.days))


def relative_day(day: date) -> str:
    """Return "Today", "Yesterday", or a date like "Sat 12 Dec" (with the year if old)."""
    current = today()
    if day == current:
        return "Today"
    if day == current - timedelta(days=1):
        return "Yesterday"
    text = f"{day:%a} {day.day} {day:%b}"
    return text if day.year == current.year else f"{text} {day.year}"


# --- Money -----------------------------------------------------------------


def is_rupee(symbol: str) -> bool:
    """Rupees are grouped as 12,34,567 and are what the sample data is written in."""
    return symbol.strip() == "₹"


def _uses_indian_grouping() -> bool:
    return is_rupee(current_app.config["CURRENCY_SYMBOL"])


def _group(number: int, indian: bool) -> str:
    """Group digits as 1,234,567 or, for rupees, 12,34,567."""
    if not indian:
        return f"{number:,}"
    digits = str(number)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *pairs, tail])


def format_money(cents: int | None, *, trim: bool = False) -> str:
    """Format minor units as a currency amount, e.g. ₹1,23,456.50.

    With `trim`, whole amounts drop the ".00" (for headline figures).
    """
    cents = int(cents or 0)
    sign = "\u2212" if cents < 0 else ""
    whole, fraction = divmod(abs(cents), 100)
    text = _group(whole, _uses_indian_grouping())
    if not (trim and fraction == 0):
        text += f".{fraction:02d}"
    return f"{sign}{current_app.config['CURRENCY_SYMBOL']}{text}"


def format_money_compact(cents: int | None) -> str:
    """Format minor units compactly, e.g. ₹24.6K, ₹1.2L or $3.4M."""
    cents = int(cents or 0)
    sign = "\u2212" if cents < 0 else ""
    value = abs(cents) / 100
    if _uses_indian_grouping():
        steps = ((1e7, "Cr"), (1e5, "L"), (1e3, "K"))
    else:
        steps = ((1e9, "B"), (1e6, "M"), (1e3, "K"))
    text = f"{value:.0f}"
    for index, (size, suffix) in enumerate(steps):
        if value >= size:
            scaled = round(value / size, 1)
            # 999.96K rounds up to the next unit rather than reading "1000K".
            if index > 0 and scaled * size >= steps[index - 1][0]:
                size, suffix = steps[index - 1]
                scaled = round(value / size, 1)
            text = f"{scaled:g}{suffix}"
            break
    return f"{sign}{current_app.config['CURRENCY_SYMBOL']}{text}"


def average(total_cents: int, count: int) -> int:
    """The mean in minor units, rounded to a whole unit of currency."""
    if count <= 0:
        return 0
    return round(total_cents / count / 100) * 100


def percent(part: int, whole: int) -> int:
    """`part` as a whole-number percentage of `whole` (0 when `whole` is 0)."""
    if whole <= 0:
        return 0
    return round(part * 100 / whole)


# --- Redirects -------------------------------------------------------------


def is_safe_path(target: str | None) -> bool:
    """True if `target` is a path on this site, so it is safe to redirect to."""
    if not target or not target.startswith("/"):
        return False
    # "//host" and "/\host" are treated by browsers as another site.
    if target.startswith("//") or target.startswith("/\\"):
        return False
    if any(ch in target for ch in "\r\n\t"):
        return False
    parts = urlsplit(target)
    return not parts.scheme and not parts.netloc


def next_path(default: str) -> str:
    """The validated `next` parameter from the form or query string."""
    target = request.form.get("next") or request.args.get("next")
    return target if is_safe_path(target) else default
