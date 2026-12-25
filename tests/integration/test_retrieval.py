"""Phase 2 end to end on the real services: PostgreSQL -> search units -> Qdrant -> hits."""

from collections.abc import Iterator, Sequence
from datetime import date

import pytest
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session
from test_versions_load import NEW_5, OLD_5, load_md

from circulartrail.config import get_settings
from circulartrail.retrieval.index import build_index
from circulartrail.retrieval.search import Retriever
from circulartrail.retrieval.units import build_units
from circulartrail.storage.queries import clause_history, issue_dates

pytestmark = pytest.mark.integration

COLLECTION = "ct_test_units"  # never one of the real collections


class LengthEmbedder:
    """Stands in for the model: this test is about storage and dates, not meaning."""

    dim = 2

    def query(self, text: str) -> list[float]:
        return [1.0, len(text) / 1000]

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.query(t) for t in texts]


@pytest.fixture
def qdrant() -> Iterator[QdrantClient]:
    client = QdrantClient(url=get_settings().qdrant_url, timeout=30)
    yield client
    client.delete_collection(COLLECTION)
    client.close()


def test_search_returns_the_wording_of_the_day(session: Session, qdrant: QdrantClient) -> None:
    load_md(session)
    units = build_units(clause_history(session))
    build_index(qdrant, COLLECTION, units, LengthEmbedder())
    retriever = Retriever(qdrant, COLLECTION, LengthEmbedder())

    def best(day: date) -> str:
        return retriever.search("keep records of transactions", day, "hybrid")[0].text

    assert best(date(2019, 1, 1)) == OLD_5
    assert best(date(2024, 1, 1)) == NEW_5
    on_2019 = retriever.search("address proof", date(2019, 1, 1), "hybrid")
    assert "6" not in {h.path for h in on_2019}  # deleted in 2018


def test_issue_dates_are_read(session: Session) -> None:
    load_md(session)
    assert issue_dates(session)["rbi-md-kyc-2016"] == date(2016, 2, 25)
