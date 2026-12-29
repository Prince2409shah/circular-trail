"""The search index in a folder, as the hosted app uses it (ADR-030)."""

from datetime import date
from pathlib import Path

from qdrant_client import QdrantClient
from test_search import CHANGE, UNITS, FakeEmbedder

from circulartrail.config import Settings
from circulartrail.retrieval.client import make_client
from circulartrail.retrieval.index import build_index, copy_index
from circulartrail.retrieval.search import Retriever


def test_an_index_in_a_folder_is_there_after_a_restart(tmp_path: Path) -> None:
    settings = Settings(qdrant_path=str(tmp_path / "index"))
    source = QdrantClient(":memory:")
    build_index(source, "t", UNITS, FakeEmbedder())
    first = make_client(settings)
    assert copy_index(source, first, "t") == len(UNITS)
    assert copy_index(source, first, "t") == len(UNITS)  # again: replaced, not doubled
    first.close()

    again = make_client(settings)
    try:
        search = Retriever(again, "t", FakeEmbedder())
        old = search.search("owner per cent", date(2020, 1, 1), limit=1)
        new = search.search("owner percent", CHANGE, limit=1)
    finally:
        again.close()
    assert "25 per cent" in old[0].text
    assert "10 percent" in new[0].text
