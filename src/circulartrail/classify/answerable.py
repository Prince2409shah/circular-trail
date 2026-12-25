"""Can the rules answer this question at all? Judged from the search results (Phase 4.7).

An experiment, not a part of the pipeline: see ADR-019. The numbers below are cheap, because
the search has to run anyway; asking the language model costs a call.
"""

from collections.abc import Sequence
from dataclasses import astuple, dataclass
from datetime import date

from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from circulartrail.retrieval.bm25 import tokenize
from circulartrail.retrieval.search import Hit, Retriever

DEPTH = 10


@dataclass(frozen=True)
class Signals:
    meaning: float  # similarity of the best hit, by the embedding model
    meaning_drop: float  # how far the 10th hit is behind the first
    words: float  # BM25 score of the best hit per question word
    overlap: float  # share of the question's words that appear in the best 3 hits
    agreement: float  # share of hits that both searches found


def signals(question: str, dense: Sequence[Hit], bm25: Sequence[Hit]) -> Signals:
    terms = set(tokenize(question))
    found = {t for h in bm25[:3] for t in tokenize(h.context)}
    both = {h.id for h in dense} & {h.id for h in bm25}
    return Signals(
        meaning=dense[0].score if dense else 0.0,
        meaning_drop=dense[0].score - dense[-1].score if dense else 0.0,
        words=bm25[0].score / len(terms) if bm25 and terms else 0.0,
        overlap=len(terms & found) / len(terms) if terms else 0.0,
        agreement=len(both) / DEPTH,
    )


def read_signals(retriever: Retriever, question: str, as_of: date) -> Signals:
    return signals(
        question,
        retriever.search(question, as_of, "dense", DEPTH),
        retriever.search(question, as_of, "bm25", DEPTH),
    )


def row(s: Signals) -> tuple[float, ...]:
    return astuple(s)


def make_model() -> Pipeline:
    return make_pipeline(StandardScaler(), LogisticRegression())
