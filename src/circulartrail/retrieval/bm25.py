"""BM25 keyword scoring, expressed as sparse vectors (Phase 2.3).

BM25 score of a document d for a query q, summed over the query's distinct terms t:

    idf(t) * tf(t,d) * (k1 + 1) / (tf(t,d) + k1 * (1 - b + b * len(d) / avg_len))

The right-hand factor depends only on the document, so it is computed here once and stored as
a sparse vector (term id -> weight). Qdrant computes idf from the collection (Modifier.IDF)
and multiplies. The query vector is 1.0 per distinct term, so a dot product IS the BM25 score.
"""

import re
import zlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from py_rust_stemmers import SnowballStemmer

K1 = 1.2  # how fast repeating a word stops helping (0 = one mention is as good as ten)
B = 0.75  # how strongly long documents are penalised (0 = not at all, 1 = fully)

_WORD = re.compile(r"[a-z0-9]+")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d)")
_STEMMER = SnowballStemmer("english")


@dataclass(frozen=True)
class SparseVector:
    indices: list[int]
    values: list[float]


def tokenize(text: str) -> list[str]:
    """Lower-case words, reduced to their stem: "₹50,000 Accounts" -> ["50000", "account"]."""
    return [_STEMMER.stem_word(w) for w in _WORD.findall(_THOUSANDS.sub("", text.lower()))]


def term_id(term: str) -> int:
    """A stable 32-bit id, so no vocabulary file is needed. Two terms may rarely collide."""
    return zlib.crc32(term.encode("utf-8"))


def average_length(texts: Sequence[str]) -> float:
    return sum(len(tokenize(t)) for t in texts) / len(texts) if texts else 0.0


def document_vector(text: str, avg_len: float) -> SparseVector:
    terms = tokenize(text)
    norm = K1 * (1 - B + B * len(terms) / avg_len) if avg_len else K1
    weights: dict[int, float] = {}
    for term, tf in Counter(terms).items():
        tid = term_id(term)
        weights[tid] = weights.get(tid, 0.0) + tf * (K1 + 1) / (tf + norm)
    return SparseVector(list(weights), list(weights.values()))


def query_vector(text: str) -> SparseVector:
    ids = sorted({term_id(t) for t in tokenize(text)})
    return SparseVector(ids, [1.0] * len(ids))
