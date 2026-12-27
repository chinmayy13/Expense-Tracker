"""The migrations, run the way a deploy runs them: `flask db upgrade`."""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = str(ROOT / "migrations")


def flask_db(database_url, *args):
    env = os.environ | {"DATABASE_URL": database_url, "SECRET_KEY": "test-secret"}
    result = subprocess.run(  # noqa: S603 - our own interpreter and arguments
        [sys.executable, "-m", "flask", "--app", "wsgi", "db", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def connect(path):
    """sqlite3's own context manager commits but leaves the file open."""
    return closing(sqlite3.connect(path))


def counts(path):
    with connect(path) as connection:
        count = "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM expenses), "
        count += "(SELECT count(*) FROM budgets)"
        tables = ("users", "expenses", "budgets")
        return dict(zip(tables, connection.execute(count).fetchone(), strict=True))


@pytest.fixture
def old_database(tmp_path):
    """A SQLite database at the first revision, holding two people's data."""
    path = tmp_path / "expenses.db"
    url = f"sqlite:///{path}"
    flask_db(url, "upgrade", "0001")
    with connect(path) as connection:
        connection.executescript(
            """
            INSERT INTO users (id, username, password_hash, created_at) VALUES
                (1, 'asha', 'x', '2026-01-01 00:00:00'),
                (2, 'ben', 'x', '2026-01-02 00:00:00');
            INSERT INTO expenses
                (user_id, description, amount_cents, category, date,
                 recurring, is_sample, created_at)
            VALUES
                (1, 'Rent', 1600000, 'housing', '2026-03-01', 1, 0, '2026-03-01 00:00:00'),
                (1, 'Lunch', 25000, 'food', '2026-03-02', 0, 0, '2026-03-02 00:00:00'),
                (2, 'Bus', 4000, 'transport', '2026-03-02', 0, 0, '2026-03-02 00:00:00');
            INSERT INTO budgets (user_id, category, limit_cents, is_sample) VALUES
                (1, 'food', 800000, 0);
            """
        )
    return path, url


def test_upgrade_and_downgrade_keep_every_row_on_sqlite(old_database):
    """SQLite rebuilds a table to change it; that must not cascade to its children."""
    path, url = old_database
    before = counts(path)
    assert before == {"users": 2, "expenses": 3, "budgets": 1}

    flask_db(url, "upgrade")
    assert counts(path) == before
    with connect(path) as connection:
        tokens = [row[0] for row in connection.execute("SELECT session_token FROM users")]
        assert len(set(tokens)) == 2 and all(len(token) >= 32 for token in tokens)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        owners = connection.execute("SELECT user_id FROM expenses ORDER BY id").fetchall()
        assert owners == [(1,), (1,), (2,)]
    assert "No new upgrade operations detected" in flask_db(url, "check")

    flask_db(url, "downgrade", "0001")
    assert counts(path) == before
    flask_db(url, "upgrade")
    assert counts(path) == before


def test_upgrade_leaves_foreign_keys_enforced(old_database):
    """Run inside a process that keeps using the engine, as `flask run` might."""
    from flask_migrate import upgrade

    path, url = old_database
    app = create_app({"SECRET_KEY": "test-secret", "SQLALCHEMY_DATABASE_URI": url})
    with app.app_context():
        upgrade(directory=MIGRATIONS)
        with db.engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        db.engine.dispose()
    assert counts(path) == {"users": 2, "expenses": 3, "budgets": 1}


def test_failed_upgrade_leaves_the_database_untouched(old_database, monkeypatch):
    """An upgrade that stops half-way must not leave half of itself behind."""
    from flask_migrate import upgrade

    class Interrupted(Exception):
        pass

    def interrupted(*args):
        raise Interrupted

    path, url = old_database
    app = create_app({"SECRET_KEY": "test-secret", "SQLALCHEMY_DATABASE_URI": url})
    with app.app_context():
        # The migration adds the column, then stops while filling it in.
        with monkeypatch.context() as patch:
            patch.setattr("secrets.token_urlsafe", interrupted)
            with pytest.raises(Interrupted):
                upgrade(directory=MIGRATIONS)
        with connect(path) as connection:
            columns = [row[1] for row in connection.execute("PRAGMA table_info(users)")]
            version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        assert "session_token" not in columns
        assert version == ("0001",)

        upgrade(directory=MIGRATIONS)  # and so it can simply be run again
        db.engine.dispose()
    assert counts(path) == {"users": 2, "expenses": 3, "budgets": 1}
    with connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0002",)


def test_upgrade_can_be_written_as_sql_for_postgresql():
    script = flask_db("postgresql://user:pw@localhost/none", "upgrade", "--sql")
    assert "ADD COLUMN session_token" in script
    assert "gen_random_uuid()" in script
    assert "pg_advisory_xact_lock" not in script  # only a live upgrade takes the lock
