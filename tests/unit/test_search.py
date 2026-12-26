"""Phase 2.4-2.5: indexing and searching, on Qdrant's in-memory mode with a fake embedder.

The fake turns a text into [mentions of money, mentions of video, 1], so "meaning" is
predictable and no model is downloaded.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta

import pytest
from qdrant_client import QdrantClient, models

from circulartrail.retrieval.index import build_index
from circulartrail.retrieval.search import Mode, Retriever, break_ties, reciprocal_rank_fusion
from circulartrail.retrieval.units import SearchUnit

CHANGE = date(2023, 4, 28)


class FakeEmbedder:
    dim = 3

    def query(self, text: str) -> list[float]:
        t = text.lower()
        return [float(t.count("money") + t.count("cash")), float(t.count("video")), 0.1]

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.query(t) for t in texts]


def unit(path: str, text: str, start: date, end: date | None = None) -> SearchUnit:
    return SearchUnit("md", path, text, text, start, end)


UNITS = [
    unit("3", "Owner means more than 25 per cent", date(2016, 2, 25), CHANGE),
    unit("3", "Owner means more than 10 percent", CHANGE),
    unit("7", "Report money laundering", date(2016, 2, 25)),
    unit("9", "Video recordings are stored in India", date(2021, 5, 10)),
]


LINKED = [
    replace(unit("28", "Simplified account", date(2016, 2, 25)), links=("16", "18")),
    unit("16", "Passport or licence", date(2016, 2, 25)),
    unit("18", "Video call", date(2021, 5, 10)),
    unit("40", "Gold", date(2016, 2, 25)),
    replace(unit("16", "Another direction", date(2016, 2, 25)), instrument_key="other"),
]


def linked_paths(day: date | None, follow: bool = True) -> list[tuple[str, str]]:
    client = QdrantClient(":memory:")
    build_index(client, "t", LINKED, FakeEmbedder())
    search = Retriever(client, "t", FakeEmbedder())
    hits = search.search("simplified account", day, "hybrid", follow_links=follow)
    return [(h.instrument_key, h.path) for h in hits]


def test_a_link_lifts_the_clause_it_points_to() -> None:
    """With so few units the plain search returns all of them; what counts is the order."""
    day = date(2024, 1, 1)
    assert set(linked_paths(day)[:3]) == {("md", "28"), ("md", "16"), ("md", "18")}
    assert set(linked_paths(day, follow=False)[:3]) != set(linked_paths(day)[:3])


def test_a_link_does_not_lead_to_a_clause_that_is_not_in_force() -> None:
    assert ("md", "18") not in linked_paths(date(2020, 1, 1))


def test_links_need_a_date() -> None:
    assert linked_paths(None) == linked_paths(None, follow=False)


@pytest.fixture
def retriever() -> Retriever:
    client = QdrantClient(":memory:")
    assert build_index(client, "t", UNITS, FakeEmbedder()) == len(UNITS)
    return Retriever(client, "t", FakeEmbedder())


def test_date_filter_switches_the_wording_on_the_exact_day(retriever: Retriever) -> None:
    before = retriever.search("owner percent", CHANGE - timedelta(days=1), "bm25")
    after = retriever.search("owner percent", CHANGE, "bm25")
    assert [h.text for h in before] == [UNITS[0].text]
    assert [h.text for h in after] == [UNITS[1].text]
    assert before[0].valid_to == CHANGE and after[0].valid_to is None
    assert after[0].context == UNITS[1].search_text


@pytest.mark.parametrize("mode", ["bm25", "dense", "hybrid"])
def test_no_mode_returns_a_clause_that_was_not_in_force(retriever: Retriever, mode: Mode) -> None:
    day = date(2017, 1, 1)
    hits = retriever.search("video owner money", day, mode)
    assert hits and all(h.in_force_on(day) for h in hits)
    assert "9" not in {h.path for h in hits}


def test_without_a_date_both_wordings_come_back(retriever: Retriever) -> None:
    assert [h.path for h in retriever.search("owner", None, "bm25")] == ["3", "3"]


def test_dense_finds_a_synonym_that_bm25_misses(retriever: Retriever) -> None:
    day = date(2024, 1, 1)
    assert retriever.search("cash", day, "bm25") == []
    assert retriever.search("cash", day, "dense")[0].path == "7"
    assert retriever.search("cash", day, "hybrid")[0].path == "7"


def test_question_without_words_is_safe(retriever: Retriever) -> None:
    assert retriever.search("???", date(2024, 1, 1), "bm25") == []


def test_rebuilding_does_not_duplicate() -> None:
    client = QdrantClient(":memory:")
    build_index(client, "t", UNITS, FakeEmbedder())
    assert build_index(client, "t", UNITS, FakeEmbedder()) == len(UNITS)


def test_bad_input_is_refused_before_the_old_index_is_dropped() -> None:
    client = QdrantClient(":memory:")
    build_index(client, "t", UNITS, FakeEmbedder())
    with pytest.raises(ValueError, match="no search units"):
        build_index(client, "t", [], FakeEmbedder())
    with pytest.raises(ValueError, match="share an id"):
        build_index(client, "t", [UNITS[0], UNITS[0]], FakeEmbedder())
    assert client.count("t").count == len(UNITS)


def test_rrf_by_hand() -> None:
    scores = reciprocal_rank_fusion([["a", "b"], ["b", "c"]], k=60)
    assert scores == pytest.approx({"a": 1 / 61, "b": 1 / 62 + 1 / 61, "c": 1 / 62})
    assert max(scores, key=lambda i: scores[i]) == "b"  # in both lists beats first in one


def test_equal_scores_are_ordered_by_id_whatever_order_qdrant_returns() -> None:
    def point(name: str, score: float) -> models.ScoredPoint:
        return models.ScoredPoint(id=name, version=0, score=score)

    one = [point("z", 9.0), point("b", 7.539205), point("a", 7.5392046), point("c", 7.0)]
    two = [point("z", 9.0), point("a", 7.539205), point("b", 7.5392046), point("c", 7.0)]
    assert [p.id for p in break_ties(one)] == ["z", "a", "b", "c"]
    assert [p.id for p in break_ties(two)] == ["z", "a", "b", "c"]


class PrefersVideo:
    """A reranker that has read the texts: only clauses about video fit."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        self.read = list(texts)
        return [float("Video" in t) for t in texts]


def test_the_reranker_puts_the_hits_in_a_new_order() -> None:
    client = QdrantClient(":memory:")
    build_index(client, "t", UNITS, FakeEmbedder())
    reranker = PrefersVideo()
    search = Retriever(client, "t", FakeEmbedder(), reranker)
    day = date(2024, 1, 1)
    assert search.search("money", day, limit=1)[0].path == "7"
    assert [h.path for h in search.search("money", day, limit=1, rerank_for="money")] == ["9"]
    assert len(reranker.read) == 3  # it read all candidates in force, not only the best one


def test_the_reranker_is_not_asked_about_nothing() -> None:
    class NeedsText:
        def scores(self, query: str, texts: Sequence[str]) -> list[float]:
            assert texts
            return [0.0] * len(texts)

    client = QdrantClient(":memory:")
    build_index(client, "t", UNITS, FakeEmbedder())
    search = Retriever(client, "t", FakeEmbedder(), NeedsText())
    assert search.search("money", date(1990, 1, 1), rerank_for="money") == []


def test_reranking_without_a_reranker_is_an_error() -> None:
    client = QdrantClient(":memory:")
    build_index(client, "t", UNITS, FakeEmbedder())
    with pytest.raises(ValueError, match="without a reranker"):
        Retriever(client, "t", FakeEmbedder()).search("money", None, rerank_for="money")


def test_links_are_followed_from_the_reranked_hits() -> None:
    """The reranker does not judge a linked clause, so it cannot push it down (E008)."""

    class LikesTheAccount:
        def scores(self, query: str, texts: Sequence[str]) -> list[float]:
            return [{"Simplified account": 3.0, "Gold": 2.0}.get(t, 0.0) for t in texts]

    client = QdrantClient(":memory:")
    build_index(client, "t", LINKED, FakeEmbedder())
    search = Retriever(client, "t", FakeEmbedder(), LikesTheAccount())
    day = date(2024, 1, 1)
    plain = search.search("account", day, rerank_for="account")
    linked = search.search("account", day, follow_links=True, rerank_for="account")
    assert [h.path for h in plain[:2]] == ["28", "40"]
    assert linked[0].path != "40" and "16" in {h.path for h in linked[:3]}
    assert "18" in {h.path for h in linked[:3]}
