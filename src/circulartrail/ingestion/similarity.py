"""Text similarity for matching clauses across documents (Phase 1.4). Standard library only.

Used twice: to find which clause of an older snapshot is the same clause as one on the
current page (paragraphs get renumbered, so paths cannot be trusted), and to map clauses of
the 2016 Master Direction to the 2025 NBFC Direction that replaced it for NBFCs.

Score = difflib ratio over word tokens, after normalising wording that changes between
editions without changing meaning: "RE"/"Regulated Entity" became "NBFC" in 2025.
A cheap word-overlap (Jaccard) filter picks candidates first, because difflib is slow on
long clauses.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

_ENTITY = re.compile(
    r"\b(regulated\s+entit(?:y|ies)|res?|nbfcs?|non-banking\s+financial\s+compan(?:y|ies))\b"
)
_WORD = re.compile(r"[a-z0-9]+")


def normalise(text: str) -> str:
    """Case, quotes, dashes and spacing do not count."""
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[\u201c\u201d\u2018\u2019\"']", "", t)  # curly and straight quotes
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", t)  # hyphens, dashes, minus
    return re.sub(r"\s+", " ", t).strip(" .;")


def tokens(text: str) -> list[str]:
    return _WORD.findall(_ENTITY.sub(" ent ", normalise(text)))


def similarity(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return SequenceMatcher(None, ta, tb, autojunk=False).ratio()


@dataclass(frozen=True)
class Match:
    index: int  # position in the candidate list
    score: float


class Matcher:
    """Precomputes candidate tokens once; answers "which candidate is most like this text"."""

    def __init__(self, candidates: Sequence[str], shortlist: int = 8) -> None:
        self._tokens = [tokens(c) for c in candidates]
        self._sets = [set(t) for t in self._tokens]
        self._shortlist = shortlist

    def best(self, text: str) -> tuple[Match | None, Match | None]:
        """Best and second-best candidate. The gap between them shows how sure the match is."""
        tq = tokens(text)
        if not tq:
            return None, None
        sq = set(tq)
        overlap = sorted(
            ((len(sq & s) / len(sq | s), i) for i, s in enumerate(self._sets) if s and sq & s),
            reverse=True,
        )[: self._shortlist]
        scored = sorted(
            (
                Match(i, SequenceMatcher(None, tq, self._tokens[i], autojunk=False).ratio())
                for _, i in overlap
            ),
            key=lambda m: (-m.score, m.index),
        )
        first = scored[0] if scored else None
        second = scored[1] if len(scored) > 1 else None
        return first, second
