"""Give every user a session token.

Sessions used to identify a user by row id. SQLite reuses the id of a deleted
row, so an old cookie could sign in as the next person to register. Sessions
now point at a random token that is replaced when the password changes.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27
"""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("session_token", sa.String(length=64), nullable=True))

    # Existing accounts each get their own token. Everyone signs in again.
    if op.get_context().as_sql:
        # `flask db upgrade --sql` writes a script instead of talking to a
        # database, so the database has to make the tokens itself.
        if op.get_context().dialect.name != "postgresql":
            raise RuntimeError("An SQL script for this revision needs PostgreSQL.")
        op.execute(
            "UPDATE users SET session_token = "
            "replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '')"
        )
    else:
        users = sa.table(
            "users", sa.column("id", sa.Integer), sa.column("session_token", sa.String)
        )
        connection = op.get_bind()
        for (user_id,) in connection.execute(sa.select(users.c.id)).all():
            connection.execute(
                users.update()
                .where(users.c.id == user_id)
                .values(session_token=secrets.token_urlsafe(32))
            )

    with op.batch_alter_table("users") as batch:
        batch.alter_column("session_token", existing_type=sa.String(length=64), nullable=False)
        batch.create_unique_constraint(op.f("uq_users_session_token"), ["session_token"])


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(op.f("uq_users_session_token"), type_="unique")
        batch.drop_column("session_token")
