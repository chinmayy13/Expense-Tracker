import logging
from logging.config import fileConfig

from flask import current_app
from sqlalchemy import text

from alembic import context

# Any fixed number: it only has to be the same in every process that migrates.
LOCK_KEY = 5183640917

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
fileConfig(config.config_file_name)
logger = logging.getLogger('alembic.env')


def get_engine():
    # Flask-SQLAlchemy 3. The template's fallback, db.get_engine(), is
    # deprecated there and warns on every run.
    return current_app.extensions['migrate'].db.engine


def get_engine_url():
    try:
        return get_engine().url.render_as_string(hide_password=False).replace(
            '%', '%%')
    except AttributeError:
        return str(get_engine().url).replace('%', '%%')


# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
config.set_main_option('sqlalchemy.url', get_engine_url())
target_db = current_app.extensions['migrate'].db

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def get_metadata():
    if hasattr(target_db, 'metadatas'):
        return target_db.metadatas[None]
    return target_db.metadata


def run_migrations_offline():
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url, target_metadata=get_metadata(), literal_binds=True
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """

    # this callback is used to prevent an auto-migration from being generated
    # when there are no changes to the schema
    # reference: http://alembic.zzzcomputing.com/en/latest/cookbook.html
    def process_revision_directives(context, revision, directives):
        if getattr(config.cmd_opts, 'autogenerate', False):
            script = directives[0]
            if script.upgrade_ops.is_empty():
                directives[:] = []
                logger.info('No changes in schema detected.')

    conf_args = current_app.extensions['migrate'].configure_args
    if conf_args.get("process_revision_directives") is None:
        conf_args["process_revision_directives"] = process_revision_directives

    connectable = get_engine()

    with connectable.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            # The whole run is one transaction (see BEGIN IMMEDIATE below).
            conf_args = dict(conf_args, transactional_ddl=True)

        context.configure(
            connection=connection,
            target_metadata=get_metadata(),
            **conf_args
        )

        if sqlite:
            # SQLite changes a column by rebuilding its table: copy the rows,
            # drop the old table, rename the copy. With foreign keys enforced,
            # dropping "users" would cascade and delete every expense and
            # budget. Enforcement has to be switched off before the
            # transaction starts; SQLite ignores the pragma inside one.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        try:
            if sqlite:
                # Python's sqlite3 opens a transaction only before INSERT,
                # UPDATE or DELETE, so each schema change would commit on its
                # own and an interrupted upgrade would stay half applied.
                # Open one now; IMMEDIATE also makes a second upgrade process
                # wait its turn.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            with context.begin_transaction():
                if connection.dialect.name == "postgresql":
                    # Several instances may start at once and each run the
                    # upgrade. The lock makes them take turns; it is released
                    # when this transaction ends.
                    connection.execute(
                        text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_KEY}
                    )
                context.run_migrations()
        finally:
            if sqlite:
                # The connection goes back to the pool, so leave it as the
                # application expects to find it.
                connection.rollback()
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
