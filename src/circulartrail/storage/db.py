"""Engine and session factories for the PostgreSQL system of record."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from circulartrail.config import Settings, get_settings


def make_engine(settings: Settings | None = None, url: str | None = None) -> Engine:
    """Create an engine for the configured database, or for an explicit URL (used by tests).

    pool_pre_ping checks a pooled connection before use, so a restarted container
    does not surface as a confusing "server closed the connection" error.
    """
    database_url = url or (settings or get_settings()).database_url
    return create_engine(database_url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a factory for ORM sessions bound to the engine.

    expire_on_commit=False keeps loaded attributes readable after commit,
    which is what ingestion scripts expect when they log what they wrote.
    """
    return sessionmaker(bind=engine, expire_on_commit=False)
