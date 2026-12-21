"""Rebuild each provision's wording over time (Phase 1.4). Pure: no database.

Sources of wording, most to least direct:
1. the current page: the wording in force now, from the provision's last change;
2. a footnote's quote of the old wording ("Before amendment, it read as: ..."): the wording
   in force before that footnote's change;
3. an older consolidated page (snapshot): the wording in force on its "updated as on" date.

Change dates come from the footnote relations of Phase 1.3. Where no source gives the
wording for a period, no version is written: as_of() then returns nothing for that clause
and date, which is the truth (we do not know), instead of a guess.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from circulartrail.ingestion.footnotes import DateBasis, FootnoteChange
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.relations import extract_relations
from circulartrail.ingestion.similarity import Matcher, normalise

# Phrases that introduce quoted old wording, as found on the KYC page (6 footnotes):
# "Deleted portion read as:", "Deleted/shifted portion read as:", "Deleted Portion of read
# as:", "Deleted portion of paragraph 26 is as follows:". Kept general for other pages.
_OLD_WORDING = re.compile(
    r"(?:deleted(?:\s*/\s*shifted)?\s+portion|before\s+(?:the\s+)?amendment|"
    r"prior\s+to\s+(?:the\s+)?(?:amendment|deletion))"
    r"[^:]{0,40}?(?:\bread\s+as|\bis\s+as\s+follows)\s*:?",
    re.IGNORECASE,
)
_QUOTES = "\"'\u201c\u201d\u2018\u2019"


@dataclass(frozen=True)
class PlannedVersion:
    path: str
    text: str
    valid_from: date
    valid_to: date | None  # None: still in force
    basis: DateBasis
    source: str  # doc_key the wording came from
    how: str  # "current", "footnote <n>", "snapshot"


@dataclass
class VersionPlan:
    versions: list[PlannedVersion] = field(default_factory=list)
    # path -> periods with no known wording, as (from, to)
    gaps: dict[str, list[tuple[date, date | None]]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    corroborated: int = 0  # versions whose wording also appears verbatim on a snapshot
    # (current path, snapshot path, score) for every gap filled from a snapshot
    snapshot_matches: list[tuple[str, str, float]] = field(default_factory=list)


@dataclass(frozen=True)
class _Event:
    on: date
    basis: DateBasis
    kind: str  # amended / inserted / deleted
    footnote: str
    old_wording: str | None


def old_wording(footnote_text: str) -> str | None:
    """The old wording quoted in a footnote, or None when it quotes none."""
    m = _OLD_WORDING.search(footnote_text)
    if not m:
        return None
    quoted = footnote_text[m.end() :].strip()
    if quoted[:1] and quoted[0] in _QUOTES:
        # "'Card'." -> Card: drop the opening quote and the closing quote (+ full stop).
        quoted = re.sub(f"[{_QUOTES}]\\.?$", "", quoted[1:])
    return quoted.strip() or None


def _events(changes: list[tuple[FootnoteChange, str]]) -> tuple[list[_Event], list[str]]:
    """Changes on one clause, in date order. Same-day changes fold into one event."""
    warnings: list[str] = []
    by_day: dict[date, _Event] = {}
    for ch, _ in changes:
        if ch.effective_on is None or ch.effective_basis is None or ch.change_kind is None:
            warnings.append(f"footnote {ch.number}: no usable date; not placed on the timeline")
            continue
        quoted = old_wording(ch.text)
        if quoted and ch.change_kind != "deleted":
            # "Amended ... Deleted portion read as: 'Card'": only the removed words are quoted,
            # not the whole old clause, so it cannot stand as the old version.
            warnings.append(f"footnote {ch.number}: quotes only a removed fragment; not used")
            quoted = None
        ev = _Event(ch.effective_on, ch.effective_basis, ch.change_kind, ch.number, quoted)
        prev = by_day.get(ev.on)
        if prev is None:
            by_day[ev.on] = ev
        elif prev.old_wording is None and ev.old_wording is not None:
            by_day[ev.on] = ev  # keep the one that tells us more
    return [by_day[d] for d in sorted(by_day)], warnings


def plan_versions(
    current: ParsedDocument,
    in_force_from: date,
    snapshots: list[ParsedDocument] | None = None,
) -> VersionPlan:
    """Plan versions for every provision of `current`.

    in_force_from: when the instrument took effect; the start of any clause never changed.
    """
    plan = VersionPlan()
    on_clause: dict[str, list[tuple[FootnoteChange, str]]] = {}
    for edge in extract_relations(current).edges:
        on_clause.setdefault(edge.target_path, []).append((edge.change, edge.target_path))

    for p in current.provisions:
        events, warns = _events(on_clause.get(p.path, []))
        plan.warnings.extend(f"{p.path}: {w}" for w in warns)
        _plan_one(plan, current.doc_key, p.path, p.text, p.is_deleted, in_force_from, events)

    for snap in snapshots or []:
        _apply_snapshot(plan, snap)
    plan.versions.sort(key=lambda v: (v.path, v.valid_from))
    return plan


def _plan_one(
    plan: VersionPlan,
    doc_key: str,
    path: str,
    text: str,
    is_deleted: bool,
    in_force_from: date,
    events: list[_Event],
) -> None:
    # Boundaries: the start of the instrument, then each change.
    gaps: list[tuple[date, date | None]] = []
    if not events:
        if not is_deleted and text.strip():
            plan.versions.append(
                PlannedVersion(path, text, in_force_from, None, "inferred", doc_key, "current")
            )
        return

    last = events[-1]
    if last.kind == "deleted":
        if not is_deleted:
            plan.warnings.append(f"{path}: last change is a deletion but the page still has text")
    elif is_deleted:
        plan.warnings.append(f"{path}: marked deleted but no deletion footnote; no current version")
    else:
        plan.versions.append(
            PlannedVersion(path, text, last.on, None, last.basis, doc_key, "current")
        )

    # Walk backwards: the wording before event i is quoted in event i's footnote and was in
    # force from event i-1 (or the start) until event i.
    for i, ev in enumerate(events):
        start = events[i - 1].on if i else in_force_from
        start_basis: DateBasis = events[i - 1].basis if i else "inferred"
        if start >= ev.on:
            continue  # change on the very first day: nothing before it
        if i == 0 and ev.kind == "inserted":
            continue  # did not exist before it was inserted
        if ev.old_wording:
            plan.versions.append(
                PlannedVersion(
                    path,
                    ev.old_wording,
                    start,
                    ev.on,
                    start_basis,
                    doc_key,
                    f"footnote {ev.footnote}",
                )
            )
        else:
            gaps.append((start, ev.on))
    if gaps:
        plan.gaps[path] = gaps


# A snapshot clause is taken as the same clause only if it is this similar to the clause's
# known wording, and clearly better than the runner-up. Paths cannot be trusted: the 2018
# page numbers definitions differently from the current one.
SNAPSHOT_MIN_SCORE = 0.6
SNAPSHOT_MIN_MARGIN = 0.05


def _apply_snapshot(plan: VersionPlan, snap: ParsedDocument) -> None:
    """Fill gaps that cover the snapshot's date with its wording, and count agreements."""
    on = snap.updated_as_on
    if on is None:
        plan.warnings.append(f"{snap.doc_key}: no 'updated as on' date; snapshot not used")
        return
    clauses = [p for p in snap.provisions if not p.is_deleted and p.text.strip()]
    exact = {normalise(p.text) for p in clauses}
    matcher = Matcher([p.text for p in clauses])
    used: set[int] = set()

    by_path: dict[str, list[PlannedVersion]] = {}
    for v in plan.versions:
        by_path.setdefault(v.path, []).append(v)
        in_force = v.valid_from <= on and (v.valid_to is None or on < v.valid_to)
        if in_force and normalise(v.text) in exact:
            plan.corroborated += 1

    for path, gaps in list(plan.gaps.items()):
        for start, end in list(gaps):
            if not (start <= on and (end is None or on < end)):
                continue
            # The wording just after the gap is the best guide to what the clause looked like.
            later = [v for v in by_path.get(path, []) if end is not None and v.valid_from >= end]
            if not later:
                break
            guide = min(later, key=lambda v: v.valid_from).text
            best, second = matcher.best(guide)
            if (
                best is None
                or best.index in used
                or best.score < SNAPSHOT_MIN_SCORE
                or (second is not None and best.score - second.score < SNAPSHOT_MIN_MARGIN)
            ):
                break
            used.add(best.index)
            src = clauses[best.index]
            plan.versions.append(
                PlannedVersion(path, src.text, start, end, "inferred", snap.doc_key, "snapshot")
            )
            plan.snapshot_matches.append((path, src.path, round(best.score, 3)))
            gaps.remove((start, end))
            break
        if not gaps:
            del plan.gaps[path]
