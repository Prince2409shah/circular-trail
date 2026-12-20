"""Fixtures for database tests.

Tests never touch the development database: they use `<db>_test`, rebuilt from the
migrations once per test session, and every test runs inside a transaction that is
rolled back, so tests cannot leak rows into each other.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from circulartrail.config import get_settings
from circulartrail.storage.db import make_engine

REPO_ROOT = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    # ConfigParser treats % as interpolation, so escape it in passwords.
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session")
def test_db_url() -> str:
    """Create the test database if needed and return its URL."""
    url = make_url(get_settings().database_url)
    test_name = f"{url.database}_test"
    admin = make_engine(url=url.set(database="postgres").render_as_string(hide_password=False))
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": test_name}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{test_name}"'))
    admin.dispose()
    return url.set(database=test_name).render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def alembic_cfg(test_db_url: str) -> Config:
    return alembic_config(test_db_url)


@pytest.fixture(scope="session")
def migrated_engine(test_db_url: str, alembic_cfg: Config) -> Iterator[Engine]:
    """Downgrade to empty, then upgrade to head: proves both directions of the migration."""
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    engine = make_engine(url=test_db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    """A session whose work is rolled back after the test.

    join_transaction_mode="create_savepoint" turns session.commit()/rollback() inside a
    test into SAVEPOINT operations, so a test can trigger a constraint error, roll back
    to the savepoint, and keep going.
    """
    connection = migrated_engine.connect()
    outer = connection.begin()
    db_session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db_session
    finally:
        db_session.close()
        outer.rollback()
        connection.close()
