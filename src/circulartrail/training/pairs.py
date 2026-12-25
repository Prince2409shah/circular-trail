"""Turn training questions into examples with right and wrong clauses (Phase 5.3).

A model learns most from wrong clauses that look right ("hard negatives"). We take them from
our own search: what it finds for the question, except the right clause. Some of those may
answer the question as well, so everything that could state the same rule is left out.
"""

import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from circulartrail.retrieval.context import ancestor_paths
from circulartrail.retrieval.units import SearchUnit
from circulartrail.training.questions import TrainingQuestion, normal
from circulartrail.training.topics import ClauseKey

NEGATIVES = 4


@dataclass(frozen=True)
class Example:
    question: str
    rule: str  # clauses with the same name state the same rule, in any version
    positive: str  # unit ids from here on
    negatives: tuple[str, ...]  # other rules, in force on the day that `positive` started
    # The same question asked on one day, to test if a model can learn dates (5.6).
    as_of: date
    dated_positive: str  # the rule as it was worded on that day
    outdated: tuple[str, ...]  # the rule in wordings that were not in force on that day


def rules(
    units: Iterable[SearchUnit], same_rule: Iterable[tuple[ClauseKey, ClauseKey]]
) -> dict[ClauseKey, str]:
    """Name the rule that each clause states: a clause and its copies share one name."""
    parent: dict[ClauseKey, ClauseKey] = {
        (u.instrument_key, u.path): (u.instrument_key, u.path) for u in units
    }

    def find(x: ClauseKey) -> ClauseKey:
        while parent[x] != x:
            x = parent[x]
        return x

    for a, b in same_rule:
        if a in parent and b in parent:
            low, high = sorted((find(a), find(b)))
            parent[high] = low
    return {c: " ".join(find(c)) for c in parent}


def _family(a: str, b: str) -> bool:
    """One clause is inside the other, so both can hold the answer."""
    return a in ancestor_paths(b) or b in ancestor_paths(a)


def _day_in(u: SearchUnit, today: date, rng: random.Random) -> date:
    last = (u.valid_to - timedelta(days=1)) if u.valid_to else max(today, u.valid_from)
    return u.valid_from + timedelta(days=rng.randint(0, (last - u.valid_from).days))


def make_examples(
    questions: Sequence[TrainingQuestion],
    units: Sequence[SearchUnit],
    rule_of: Mapping[ClauseKey, str],
    search: Callable[[str, date], Sequence[str]],
    today: date,
    seed: int = 0,
) -> list[Example]:
    """`search(question, day)` returns unit ids, best first."""
    rng = random.Random(seed)
    by_id = {u.id: u for u in units}
    by_start = {(u.instrument_key, u.path, u.valid_from): u for u in units}
    wordings: dict[str, list[SearchUnit]] = {}
    for u in units:
        wordings.setdefault(rule_of[u.instrument_key, u.path], []).append(u)

    out = []
    for q in questions:
        right = by_start[q.instrument_key, q.path, q.valid_from]
        rule = rule_of[right.instrument_key, right.path]
        same_words = {normal(w.text) for w in wordings[rule]}

        def wrong(
            u: SearchUnit,
            right: SearchUnit = right,
            rule: str = rule,
            same_words: set[str] = same_words,
        ) -> bool:
            return (
                rule_of[u.instrument_key, u.path] != rule
                and normal(u.text) not in same_words
                and not (u.instrument_key == right.instrument_key and _family(u.path, right.path))
            )

        found = [by_id[i] for i in search(q.question, q.valid_from)]
        dated = rng.choice(wordings[rule])
        as_of = _day_in(dated, today, rng)
        out.append(
            Example(
                question=q.question,
                rule=rule,
                positive=right.id,
                negatives=tuple(u.id for u in found if wrong(u))[:NEGATIVES],
                as_of=as_of,
                dated_positive=dated.id,
                outdated=tuple(u.id for u in wordings[rule] if not u.in_force_on(as_of)),
            )
        )
    return out
