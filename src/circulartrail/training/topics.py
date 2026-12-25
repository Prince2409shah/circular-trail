"""Split the clauses by topic, so that a model is never tested on what it was trained on (5.1).

Splitting the questions at random would leak: paragraph 10 of the 2016 direction and its copy
in the 2025 direction say the same thing, and so do two versions of one clause. A topic is
therefore a whole paragraph with all its sub-clauses, all their versions, and every paragraph
that is linked to it as "the same rule" or holds the same words.

The roadmap asked for a split by document. We have two documents and one replaced the other, so
the topic is the largest unit that can be held out.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from circulartrail.evaluation.retrieval import Question
from circulartrail.retrieval.units import SearchUnit
from circulartrail.training.questions import MIN_CHARS, normal

ClauseKey = tuple[str, str]  # instrument_key, path


def paragraph(path: str) -> str:
    """The outermost level: "16(a)(ii)" -> "16", "Annex I/(A)" -> "Annex I"."""
    return re.split(r"[/(]", path, maxsplit=1)[0]


class _Groups:
    """Union-find: puts things that belong together, directly or through others, in one group."""

    def __init__(self) -> None:
        self._parent: dict[ClauseKey, ClauseKey] = {}

    def find(self, x: ClauseKey) -> ClauseKey:
        self._parent.setdefault(x, x)
        while self._parent[x] != x:
            x = self._parent[x]
        return x

    def join(self, a: ClauseKey, b: ClauseKey) -> None:
        # The smaller name wins, so the result does not depend on the order of the input.
        low, high = sorted((self.find(a), self.find(b)))
        self._parent[high] = low


def topics(
    units: Iterable[SearchUnit], same_rule: Iterable[tuple[ClauseKey, ClauseKey]]
) -> dict[ClauseKey, str]:
    """Map every paragraph to the name of its topic."""
    groups = _Groups()
    first_with: dict[str, ClauseKey] = {}
    for u in units:
        here = (u.instrument_key, paragraph(u.path))
        groups.find(here)
        if len(u.text) >= MIN_CHARS:
            groups.join(here, first_with.setdefault(normal(u.text), here))
    for (key_a, path_a), (key_b, path_b) in same_rule:
        groups.join((key_a, paragraph(path_a)), (key_b, paragraph(path_b)))
    return {p: " ".join(groups.find(p)) for p in list(groups._parent)}


@dataclass(frozen=True)
class Folds:
    of_topic: dict[str, int]  # only topics that an evaluation question is about
    of_question: dict[str, int]


def make_folds(questions: Sequence[Question], topic_of: Mapping[ClauseKey, str], n: int) -> Folds:
    """Spread the evaluation questions over n folds. A topic is never in two folds.

    For fold k, a model trains on every topic outside fold k and is tested on the questions of
    fold k. After n rounds, each question was answered once by a model that never saw its topic.
    """
    # A question about two topics ties them together.
    groups = _Groups()
    asked = {
        q.id: sorted({topic_of[q.instrument_key, paragraph(p)] for p in q.relevant_paths})
        for q in questions
    }
    for names in asked.values():
        for name in names:
            groups.join(("", names[0]), ("", name))
    members: dict[ClauseKey, list[str]] = {}
    for qid, names in asked.items():
        members.setdefault(groups.find(("", names[0])), []).append(qid)

    # Largest group first, always into the emptiest fold: a simple way to even them out.
    of_question: dict[str, int] = {}
    size = [0] * n
    fold_of_group: dict[ClauseKey, int] = {}
    for group, ids in sorted(members.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        fold = size.index(min(size))
        size[fold] += len(ids)
        fold_of_group[group] = fold
        of_question.update(dict.fromkeys(ids, fold))
    of_topic = {
        name: fold_of_group[groups.find(("", name))] for names in asked.values() for name in names
    }
    return Folds(of_topic, of_question)
