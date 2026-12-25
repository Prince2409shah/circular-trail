"""Build dated search units from clause versions (Phase 2.2). Pure: no database.

A search unit is what the index stores: one clause, one searchable text, one validity period.
A clause's searchable text includes its parents' wording, so it changes when the clause OR a
parent is amended. Each clause version is therefore cut at every date a parent changed:

    parent 31     |---- old lead-in ----|---- new lead-in ---->
    clause 31(a)  |-------------- one wording ---------------->
    units         |------ unit 1 -------|------ unit 2 ------->
"""

import uuid
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date

from circulartrail.retrieval.context import Clause, ancestor_paths, contextual_text, own_text
from circulartrail.storage.queries import ClauseVersion

_ID_NAMESPACE = uuid.UUID("6f3f0c1e-5d0f-4a59-9d1c-0c7a5b1f2e11")


@dataclass(frozen=True)
class SearchUnit:
    instrument_key: str
    path: str
    text: str  # the clause's own words: what is shown and cited
    search_text: str  # what is indexed: parents' words + own words (or own words only)
    valid_from: date
    valid_to: date | None  # exclusive; None = still in force
    links: tuple[str, ...] = ()  # clauses of the same instrument that this wording points to

    @property
    def id(self) -> str:
        """Same unit, same id on every run, so re-indexing overwrites instead of duplicating."""
        return str(
            uuid.uuid5(_ID_NAMESPACE, f"{self.instrument_key}|{self.path}|{self.valid_from}")
        )

    def in_force_on(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day < self.valid_to)


def _earlier(a: date | None, b: date | None) -> date | None:
    """The earlier of two end dates, where None means "never ends"."""
    if a is None or b is None:
        return a or b
    return min(a, b)


def _wording_on(versions: list[ClauseVersion], day: date) -> ClauseVersion | None:
    """The version in force on `day`. `versions` is sorted by start and never overlaps."""
    i = bisect_right(versions, day, key=lambda v: v.valid_from) - 1
    if i < 0:
        return None
    v = versions[i]
    return v if v.valid_to is None or day < v.valid_to else None


def build_units(
    versions: Iterable[ClauseVersion],
    repealed_on: Mapping[str, date] | None = None,
    with_context: bool = True,
    references: Mapping[tuple[str, str, date], tuple[str, ...]] | None = None,
) -> list[SearchUnit]:
    """Turn clause versions into search units.

    repealed_on   instrument_key -> the day another instrument replaced it. The page of a
                  repealed direction still shows its clauses, so their versions look open-ended.
    with_context  False indexes the clause's own words only; used to measure what context adds.
    references    (instrument_key, path, valid_from) -> the clauses that wording points to.
    """
    repealed_on = repealed_on or {}
    references = references or {}
    history: dict[tuple[str, str], list[ClauseVersion]] = {}
    for v in versions:
        history.setdefault((v.instrument_key, v.path), []).append(v)
    for clause_versions in history.values():
        clause_versions.sort(key=lambda v: v.valid_from)

    units: list[SearchUnit] = []
    for (key, path), clause_versions in history.items():
        parents = [history[key, p] for p in ancestor_paths(path) if (key, p) in history]
        for v in clause_versions:
            own = own_text(Clause(path, v.heading, v.text))
            end = _earlier(v.valid_to, repealed_on.get(key))
            if not own or (end is not None and end <= v.valid_from):
                continue
            links = references.get((key, path, v.valid_from), ())
            units.extend(
                replace(u, links=links)
                for u in _split(key, path, v, own, end, parents if with_context else [])
            )
    return units


def _split(
    key: str,
    path: str,
    v: ClauseVersion,
    own: str,
    end: date | None,
    parents: list[list[ClauseVersion]],
) -> list[SearchUnit]:
    cuts = {v.valid_from}
    for parent in parents:
        for pv in parent:
            cuts.update(
                d
                for d in (pv.valid_from, pv.valid_to)
                if d is not None and v.valid_from < d and (end is None or d < end)
            )
    starts = sorted(cuts)

    out: list[SearchUnit] = []
    for start, stop in zip(starts, [*starts[1:], end], strict=True):
        clauses = {path: Clause(path, v.heading, v.text)}
        for parent in parents:
            pv_now = _wording_on(parent, start)
            if pv_now is not None:
                clauses[pv_now.path] = Clause(pv_now.path, pv_now.heading, pv_now.text)
        search_text = contextual_text(path, clauses)
        if out and out[-1].search_text == search_text:
            # The parent's row changed but not its words: extend instead of duplicating.
            out[-1] = SearchUnit(key, path, own, search_text, out[-1].valid_from, stop)
        else:
            out.append(SearchUnit(key, path, own, search_text, start, stop))
    return out
