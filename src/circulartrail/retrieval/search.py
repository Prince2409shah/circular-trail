"""Search the index: BM25, dense or hybrid, with or without a date filter (Phase 2.5).

Hybrid search can also follow links (Phase 4.2): when a good hit says "as per paragraph 23",
paragraph 23 joins the candidates even if it shares no word with the question.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

from qdrant_client import QdrantClient, models

from circulartrail.retrieval.bm25 import query_vector
from circulartrail.retrieval.embed import Embedder
from circulartrail.retrieval.index import DENSE, OPEN_END, SPARSE
from circulartrail.retrieval.rerank import Reranker

Mode = Literal["bm25", "dense", "hybrid"]

RRF_K = 60  # from the original RRF paper (Cormack et al., 2009)
CANDIDATES = 50  # how deep each list goes before fusion
TIE_MARGIN = 20  # extra results fetched, so that a tie at the cut-off is broken by us
LINK_SEEDS = 3  # follow the links of this many top hits
RERANK_DEPTH = 20  # how many hits the reranker reads; its time grows with this number
SAME_SCORE = 1e-4  # smaller gaps are float32 rounding noise, not a better match


@dataclass(frozen=True)
class Hit:
    id: str
    score: float  # comparable only within one mode
    instrument_key: str
    path: str
    text: str  # the clause's own words
    context: str  # parents' words + own words
    valid_from: date
    valid_to: date | None
    links: tuple[str, ...] = ()  # clauses of the same instrument that this one points to

    def in_force_on(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day < self.valid_to)


def in_force_filter(as_of: date) -> models.Filter:
    """valid_from <= as_of < valid_to, checked by Qdrant while it searches (a pre-filter)."""
    day = as_of.toordinal()
    return models.Filter(
        must=[
            models.FieldCondition(key="valid_from", range=models.Range(lte=day)),
            models.FieldCondition(key="valid_to", range=models.Range(gt=day)),
        ]
    )


def reciprocal_rank_fusion(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> dict[str, float]:
    """Score each id by the sum of 1 / (k + rank) over the lists it appears in.

    Only ranks are used, because BM25 scores (0 to about 30) and cosine scores (-1 to 1) are
    on different scales and cannot be added.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


def break_ties(points: Sequence[models.ScoredPoint]) -> list[models.ScoredPoint]:
    """Put equal scores in id order. `points` must be sorted, best first.

    A clause whose wording did not change scores the same in each of its periods, and Qdrant
    orders such ties differently after each rebuild, so the metrics would change between runs.
    """
    groups: list[list[models.ScoredPoint]] = []
    for p in points:
        if groups and groups[-1][-1].score - p.score < SAME_SCORE:
            groups[-1].append(p)
        else:
            groups.append([p])
    return [p for group in groups for p in sorted(group, key=lambda p: str(p.id))]


def _fuse(lists: Sequence[Sequence[Hit]]) -> list[Hit]:
    """All hits of the lists, best first, with their fused score."""
    fused = reciprocal_rank_fusion([[h.id for h in hits] for hits in lists])
    by_id = {h.id: h for hits in lists for h in hits}
    # The id breaks ties, so equal scores give the same order on every run.
    best = sorted(fused, key=lambda i: (-fused[i], i))
    return [replace(by_id[i], score=fused[i]) for i in best]


def _to_hit(point: models.ScoredPoint | models.Record) -> Hit:
    p = point.payload or {}
    return Hit(
        id=str(point.id),
        score=point.score if isinstance(point, models.ScoredPoint) else 0.0,
        instrument_key=p["instrument_key"],
        path=p["path"],
        text=p["text"],
        context=p["context"],
        links=tuple(p.get("links", ())),
        valid_from=date.fromordinal(p["valid_from"]),
        valid_to=None if p["valid_to"] == OPEN_END else date.fromordinal(p["valid_to"]),
    )


class Retriever:
    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        embedder: Embedder,
        reranker: Reranker | None = None,
    ) -> None:
        self._client = client
        self._collection = collection
        self._embedder = embedder
        self._reranker = reranker

    def search(
        self,
        query: str,
        as_of: date | None,
        mode: Mode = "hybrid",
        limit: int = 10,
        follow_links: bool = False,
        rerank_for: str | None = None,
    ) -> list[Hit]:
        """Return the best hits. as_of=None searches every period: an evaluation baseline only.

        follow_links works in hybrid mode with a date, because a link leads to the wording of
        one day. rerank_for is the question that the reranker compares the best hits with; it
        can differ from `query`, which may hold extra search terms.
        """
        if mode == "bm25":
            return self._bm25(query, as_of, limit)
        if mode == "dense":
            return self._dense(query, as_of, limit)

        depth = max(limit, CANDIDATES)
        lists = [self._bm25(query, as_of, depth), self._dense(query, as_of, depth)]
        fused = _fuse(lists)
        if rerank_for is not None:
            fused = self._rerank(rerank_for, fused[: max(limit, RERANK_DEPTH)])
            # Links are followed afterwards: they start from better hits, and the reranker
            # cannot push a linked clause down for not looking like the question.
            lists = [fused]
        if follow_links and as_of:
            linked = self._linked(fused[:LINK_SEEDS], as_of)
            if linked:
                fused = _fuse([*lists, linked])
        return fused[:limit]

    def _rerank(self, query: str, hits: Sequence[Hit]) -> list[Hit]:
        if self._reranker is None:
            raise ValueError("this retriever was made without a reranker")
        if not hits:  # no rule was in force that day, and models dislike an empty list
            return []
        scores = self._reranker.scores(query, [h.context for h in hits])
        scored = [replace(h, score=s) for h, s in zip(hits, scores, strict=True)]
        return sorted(scored, key=lambda h: (-h.score, h.id))

    def _linked(self, seeds: Sequence[Hit], as_of: date) -> list[Hit]:
        """The clauses that the seeds point to, in the wording of the day, best seed first."""
        wanted = list(dict.fromkeys((h.instrument_key, path) for h in seeds for path in h.links))
        if not wanted:
            return []
        in_force = in_force_filter(as_of).must
        assert isinstance(in_force, list)
        points, _ = self._client.scroll(
            self._collection,
            scroll_filter=models.Filter(
                must=[
                    *in_force,
                    models.FieldCondition(
                        key="path", match=models.MatchAny(any=sorted({p for _, p in wanted}))
                    ),
                ]
            ),
            limit=len(wanted) * 4,  # another direction can use the same paragraph numbers
            with_payload=True,
        )
        found = {(h.instrument_key, h.path): h for h in map(_to_hit, points)}
        return [found[w] for w in wanted if w in found]

    def _bm25(self, query: str, as_of: date | None, limit: int) -> list[Hit]:
        q = query_vector(query)
        if not q.indices:
            return []
        return self._query(
            models.SparseVector(indices=q.indices, values=q.values), SPARSE, as_of, limit
        )

    def _dense(self, query: str, as_of: date | None, limit: int) -> list[Hit]:
        return self._query(self._embedder.query(query), DENSE, as_of, limit)

    def _query(
        self,
        vector: models.SparseVector | list[float],
        using: str,
        as_of: date | None,
        limit: int,
    ) -> list[Hit]:
        response = self._client.query_points(
            self._collection,
            query=vector,
            using=using,
            query_filter=in_force_filter(as_of) if as_of else None,
            limit=limit + TIE_MARGIN,
            with_payload=True,
        )
        points = break_ties(response.points)
        return [_to_hit(p) for p in points[:limit]]
