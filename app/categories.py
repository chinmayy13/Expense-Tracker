"""The fixed set of spending categories.

`key` is what gets stored in the database, so keys must never be renamed
without a data migration. `icon` names a symbol in static/img/icons.svg.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    icon: str


CATEGORIES: tuple[Category, ...] = (
    Category("food", "Food & dining", "utensils"),
    Category("transport", "Transport", "bus"),
    Category("housing", "Housing", "house"),
    Category("bills", "Bills & utilities", "zap"),
    Category("shopping", "Shopping", "shopping-bag"),
    Category("entertainment", "Entertainment", "ticket"),
    Category("health", "Health", "heart-pulse"),
    Category("other", "Other", "shapes"),
)

CATEGORY_KEYS: tuple[str, ...] = tuple(c.key for c in CATEGORIES)
_BY_KEY = {c.key: c for c in CATEGORIES}
_FALLBACK = _BY_KEY["other"]


def get_category(key: str) -> Category:
    """Return the category for `key`, or "Other" for a key no longer defined."""
    return _BY_KEY.get(key, _FALLBACK)
