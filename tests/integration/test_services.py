"""Smoke tests: both services are reachable. Run with: uv run pytest -m integration"""

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import create_engine, text

from circulartrail.config import get_settings

pytestmark = pytest.mark.integration


def test_postgres_answers_select_1() -> None:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar_one() == 1


def test_qdrant_lists_collections() -> None:
    client = QdrantClient(url=get_settings().qdrant_url)
    assert client.get_collections() is not None
