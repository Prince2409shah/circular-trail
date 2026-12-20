"""Alembic environment: connects migrations to our models and settings."""

from logging.config import fileConfig

from alembic import context

from circulartrail.storage.db import make_engine
from circulartrail.storage.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Autogenerate compares the live database against these models.
target_metadata = Base.metadata


def _database_url() -> str | None:
    """An explicit sqlalchemy.url (set by the test suite) wins; otherwise use Settings."""
    return config.get_main_option("sqlalchemy.url")


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of running it (`alembic upgrade head --sql`)."""
    url = _database_url() or make_engine().url.render_as_string(hide_password=False)
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live database inside one transaction."""
    engine = make_engine(url=_database_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
