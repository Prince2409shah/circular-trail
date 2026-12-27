"""Which wording of a clause applied on a day, and which documents changed it (Phase 4.3)."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session, sessionmaker

from circulartrail.retrieval.context import ancestor_paths
from circulartrail.storage.queries import (
    ClauseChange,
    ClauseVersion,
    Counterpart,
    clause_changes,
    clause_origin,
    clause_versions,
    counterparts,
)

# replaced: a newer direction took over. unknown: the clause existed, its wording is not known.
Status = Literal["in_force", "not_yet", "deleted", "replaced", "unknown"]


@dataclass(frozen=True)
class ClauseTrail:
    instrument_key: str
    path: str
    as_of: date
    status: Status
    version: ClauseVersion | None  # the wording in force on the day
    changes: tuple[ClauseChange, ...]  # oldest first; parents and older counterparts included
    older: tuple[Counterpart, ...]
    newer: tuple[Counterpart, ...]
    replaced_by: str | None = None
    replaced_on: date | None = None
    has_predecessor: bool = False  # the document replaced an older one

    @property
    def predecessor_unknown(self) -> bool:
        """The document replaced an older one, but no older version of this clause was matched."""
        return self.has_predecessor and not self.older

    @property
    def last_change(self) -> ClauseChange | None:
        """The change that led to the wording of the day."""
        past = [c for c in self.changes if c.effective_on and c.effective_on <= self.as_of]
        return past[-1] if past else None

    @property
    def later_changes(self) -> list[ClauseChange]:
        return [c for c in self.changes if c.effective_on and c.effective_on > self.as_of]


def resolve(session: Session, key: str, path: str, as_of: date) -> ClauseTrail:
    origin = clause_origin(session, key, path)
    if origin is None:
        raise LookupError(f"{key} has no clause {path}")
    own = clause_changes(session, key, path)
    older = counterparts(session, key, path, "older")
    # An older clause's changes belong to this one's story: the 2025 Direction kept the rules.
    # So do the parents' changes: a footnote on 64 "inserted" also inserted 64(A).
    found = [
        c
        for k, p in [(key, path), *((o.instrument_key, o.path) for o in older)]
        for c in clause_changes(session, k, *ancestor_paths(p), p)
    ]
    changes = sorted(dict.fromkeys(found), key=lambda c: c.effective_on or date.max)

    version = next(
        (
            v
            for v in clause_versions(session, key, path)
            if v.valid_from <= as_of and (v.valid_to is None or as_of < v.valid_to)
        ),
        None,
    )
    replaced = origin.replaced_on is not None and origin.replaced_on <= as_of
    status = _status(own, version, replaced, origin.issued_on, as_of)
    return ClauseTrail(
        instrument_key=key,
        path=path,
        as_of=as_of,
        status=status,
        version=version if status == "in_force" else None,
        changes=tuple(changes),
        older=tuple(older),
        newer=tuple(counterparts(session, key, path, "newer")),
        replaced_by=origin.replaced_by,
        replaced_on=origin.replaced_on,
        has_predecessor=origin.has_predecessor,
    )


def _status(
    changes: list[ClauseChange],
    version: ClauseVersion | None,
    replaced: bool,
    issued_on: date | None,
    as_of: date,
) -> Status:
    if replaced:
        return "replaced"
    if version is not None:
        return "in_force"
    if issued_on is not None and as_of < issued_on:
        return "not_yet"
    past = [c for c in changes if c.effective_on and c.effective_on <= as_of]
    if past and past[-1].kind == "deleted":
        return "deleted"
    if not past and changes and changes[0].kind == "inserted":
        return "not_yet"
    return "unknown"


class TrailReader:
    """Gives the answering pipeline trails without handing it a database session."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def trail(self, key: str, path: str, as_of: date) -> ClauseTrail:
        with self._sessions() as session:
            return resolve(session, key, path, as_of)


def describe(t: ClauseTrail) -> str:
    """The trail in lines a person can read."""
    lines = [f"{t.instrument_key} {t.path} on {t.as_of}: {t.status.replace('_', ' ')}"]
    if t.version:
        until = t.version.valid_to or "today"
        lines.append(f"  wording in force {t.version.valid_from} to {until}")
    if t.status == "replaced":
        where = ", ".join(f"{c.path} (similarity {c.confidence:.2f})" for c in t.newer)
        lines.append(f"  replaced by {t.replaced_by} on {t.replaced_on}: {where or 'no match'}")
    if t.older:
        lines.append("  earlier as " + ", ".join(f"{c.instrument_key} {c.path}" for c in t.older))
    for c in t.changes:
        unsure = "" if c.basis == "explicit" else f" (date {c.basis})"
        lines.append(f"  {c.effective_on} {c.path} {c.kind} by {c.source_title}{unsure}")
    if not t.changes:
        lines.append("  no recorded amendment")
    if t.predecessor_unknown:
        lines.append(
            "  its counterpart in the older document is not known, so this may be incomplete"
        )
    return "\n".join(lines)
