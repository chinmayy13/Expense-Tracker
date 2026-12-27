from datetime import date

import pytest

from app import config
from app.utils import (
    Month,
    average,
    format_money,
    format_money_compact,
    is_safe_path,
    percent,
    relative_day,
)


def test_month_parse():
    assert Month.parse("2026-03") == Month(2026, 3)
    for bad in (None, "", "2026", "2026-13", "2026-00", "1999-01", "abc-de", "2026-03-01"):
        assert Month.parse(bad) is None


def test_month_arithmetic():
    assert Month(2026, 1).prev() == Month(2025, 12)
    assert Month(2025, 12).next() == Month(2026, 1)
    assert Month(2026, 3).shift(-14) == Month(2025, 1)
    assert Month(2024, 2).days == 29
    assert Month(2026, 2).last_day == date(2026, 2, 28)
    assert Month(2026, 12).end == date(2027, 1, 1)
    assert Month(2026, 2).day(31) == date(2026, 2, 28)
    assert Month(2026, 3).label == "March 2026"
    assert Month(2025, 12) < Month(2026, 1)


def test_money_uses_indian_grouping_for_rupees(ctx):
    assert format_money(0) == "₹0.00"
    assert format_money(5) == "₹0.05"
    assert format_money(123456) == "₹1,234.56"
    assert format_money(12345678) == "₹1,23,456.78"
    assert format_money(1234567890) == "₹1,23,45,678.90"
    assert format_money(150000, trim=True) == "₹1,500"
    assert format_money(150050, trim=True) == "₹1,500.50"
    assert format_money(-250000, trim=True) == "\u2212₹2,500"
    assert format_money(None) == "₹0.00"


def test_money_uses_western_grouping_otherwise(app, ctx):
    app.config["CURRENCY_SYMBOL"] = "$"
    assert format_money(12345678) == "$123,456.78"
    assert format_money_compact(250000000) == "$2.5M"


def test_money_compact(ctx):
    assert format_money_compact(99900) == "₹999"
    assert format_money_compact(2460000) == "₹24.6K"
    assert format_money_compact(15000000) == "₹1.5L"
    assert format_money_compact(9996000) == "₹1L"  # not "100K"
    assert format_money_compact(250000000) == "₹25L"
    assert format_money_compact(3000000000) == "₹3Cr"


def test_average_and_percent():
    assert average(100000, 3) == 33300
    assert average(100, 0) == 0
    assert percent(1, 3) == 33
    assert percent(5, 0) == 0
    assert percent(-25, 100) == -25


def test_relative_day(ctx):
    assert relative_day(date(2026, 3, 18)) == "Today"
    assert relative_day(date(2026, 3, 17)) == "Yesterday"
    assert relative_day(date(2026, 3, 9)) == "Mon 9 Mar"
    assert relative_day(date(2025, 12, 31)) == "Wed 31 Dec 2025"


@pytest.mark.parametrize(
    ("target", "safe"),
    [
        ("/", True),
        ("/expenses?month=2026-03&q=a%20b", True),
        ("", False),
        (None, False),
        ("expenses", False),
        ("//evil.example", False),
        ("/\\evil.example", False),
        ("https://evil.example", False),
        ("javascript:alert(1)", False),
        ("/ok\r\nSet-Cookie: x=1", False),
    ],
)
def test_is_safe_path(target, safe):
    assert is_safe_path(target) is safe


def test_database_uri():
    assert config.database_uri(None) == "sqlite:///expenses.db"
    assert config.database_uri("postgres://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert config.database_uri("postgresql://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert config.database_uri("sqlite:////tmp/x.db") == "sqlite:////tmp/x.db"


def test_timezone_falls_back_to_utc():
    assert str(config.timezone("Asia/Kolkata")) == "Asia/Kolkata"
    assert str(config.timezone("Not/AZone")) == "UTC"
    assert str(config.timezone(None)) == "UTC"


def test_secret_key_is_created_once(tmp_path):
    first = config.load_or_create_secret_key(str(tmp_path))
    assert len(first) == 64
    assert config.load_or_create_secret_key(str(tmp_path)) == first


def test_flag_settings_are_strict():
    for text in ("1", "true", "True", " YES ", "on", '"true"'):
        assert config.flag("X", text, False) is True
    for text in ("0", "false", "FALSE", "no", " off ", "'false'"):
        assert config.flag("X", text, True) is False
    for blank in (None, "", "  "):
        assert config.flag("X", blank, True) is True
        assert config.flag("X", blank, False) is False
    for typo in ("ture", "disabled", "2", "false # no sign-ups"):
        with pytest.raises(RuntimeError, match="X must be true or false"):
            config.flag("X", typo, True)


def test_whole_number_settings():
    assert config.whole_number("X", None, 1) == 1
    assert config.whole_number("X", "", 1) == 1
    assert config.whole_number("X", " 0 ", 1) == 0
    assert config.whole_number("X", "2", 1) == 2
    for bad in ("one", "1.5", "-1"):
        with pytest.raises(RuntimeError, match="X must be a whole number"):
            config.whole_number("X", bad, 1)


def test_blank_environment_values_fall_back_to_defaults(monkeypatch):
    for name in ("TRUSTED_PROXIES", "ALLOW_SIGNUP", "CURRENCY_SYMBOL", "RATELIMIT_STORAGE_URI"):
        monkeypatch.setenv(name, "")
    settings = config.default_config()
    assert settings["TRUSTED_PROXIES"] == 1
    assert settings["ALLOW_SIGNUP"] is True
    assert settings["CURRENCY_SYMBOL"] == "₹"
    assert settings["RATELIMIT_STORAGE_URI"] == "memory://"

    monkeypatch.setenv("ALLOW_SIGNUP", "off")
    assert config.default_config()["ALLOW_SIGNUP"] is False


def test_currency_symbol_is_kept_as_written(monkeypatch):
    for written, expected in (("CHF ", "CHF "), ("$", "$"), ("  ", "₹"), ("₹ ", "₹ ")):
        monkeypatch.setenv("CURRENCY_SYMBOL", written)
        assert config.default_config()["CURRENCY_SYMBOL"] == expected


def test_money_with_a_spaced_symbol(app):
    with app.app_context():
        app.config["CURRENCY_SYMBOL"] = "CHF "
        assert format_money(123456) == "CHF 1,234.56"
        # Rupees keep their grouping when written with a space.
        app.config["CURRENCY_SYMBOL"] = "₹ "
        assert format_money(12345678) == "₹ 1,23,456.78"
