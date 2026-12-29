"""What changed in a clause between two days (Phase 4.4)."""

import difflib
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from circulartrail.graph.trail import ClauseTrail, TrailReader
from circulartrail.storage.queries import ClauseChange

_WORD = re.compile(r"[^\s/]+|/")  # "updation/" and "updation /" are the same words

Outcome = Literal["same", "changed", "added", "removed", "unknown"]


@dataclass(frozen=True)
class Edit:
    kind: Literal["same", "removed", "added"]
    text: str


@dataclass(frozen=True)
class Comparison:
    before: ClauseTrail
    after: ClauseTrail
    outcome: Outcome
    edits: tuple[Edit, ...]
    because: tuple[ClauseChange, ...]  # the amendments made between the two days
    note: str = ""  # set when a document was replaced in between


def diff_words(old: str, new: str) -> tuple[Edit, ...]:
    """The two texts as runs of kept, removed and added words."""
    a, b = _WORD.findall(old), _WORD.findall(new)
    edits: list[Edit] = []
    # autojunk would treat frequent words such as "the" as noise in texts of 200+ words.
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            edits.append(Edit("same", " ".join(a[a1:a2])))
            continue
        if a2 > a1:
            edits.append(Edit("removed", " ".join(a[a1:a2])))
        if b2 > b1:
            edits.append(Edit("added", " ".join(b[b1:b2])))
    return tuple(edits)


def compare(reader: TrailReader, key: str, path: str, start: date, end: date) -> Comparison:
    """Compare one clause on two days, across the replacement of one direction by another.

    `key` and `path` may name the clause as it is on either day.
    """
    if start >= end:
        raise ValueError(f"the first date must be earlier than the second: {start}, {end}")
    before, after = reader.trail(key, path, start), reader.trail(key, path, end)
    note = ""
    if before.status == "not_yet" and before.older:
        best = before.older[0]
        before = reader.trail(best.instrument_key, best.path, start)
    if after.status == "replaced" and after.newer:
        best = after.newer[0]
        after = reader.trail(best.instrument_key, best.path, end)
    elif after.status == "replaced" and after.replaced_on and start < after.replaced_on:
        # No counterpart is known, so the last wording is the furthest we can compare.
        note = (
            f"{after.replaced_by} replaced this document on {after.replaced_on}; no matching "
            "clause was found there, so this is a comparison with the last wording before that"
        )
        after = reader.trail(key, path, after.replaced_on - timedelta(days=1))
    if before.instrument_key != after.instrument_key:
        note = f"moved into {after.instrument_key} on {before.replaced_on}, matched by similar text"

    old, new = before.version, after.version
    edits: tuple[Edit, ...] = ()
    outcome: Outcome
    if old and new:
        edits = diff_words(old.text, new.text)
        outcome = "same" if all(e.kind == "same" for e in edits) else "changed"
    elif new and before.status == "not_yet" and before.has_predecessor:
        # Not proof of a new rule: its counterpart may exist without having been matched.
        outcome = "unknown"
        note = "no matching clause was found in the document that this one replaced"
    elif new and before.status == "not_yet":
        outcome = "added"
    elif old and after.status == "deleted":
        outcome = "removed"
    else:
        outcome = "unknown"
        if new and before.status == "unknown":
            # RBI's page keeps the newest text of an amended clause, not always the one before.
            missing = (
                f"the wording on {start} is not in our documents, only that it was changed later"
            )
            note = f"{missing}; {note}" if note else missing
    changes = after.changes if len(after.changes) >= len(before.changes) else before.changes
    because = tuple(c for c in changes if c.effective_on and start < c.effective_on <= end)
    return Comparison(before, after, outcome, edits, because, note)


def describe(c: Comparison) -> str:
    b, a = c.before, c.after
    lines = [
        f"{b.instrument_key} {b.path} on {b.as_of} -> {a.instrument_key} {a.path} on {a.as_of}"
    ]
    lines.append(f"  {c.outcome}" + (f" ({b.status} -> {a.status})" if not c.edits else ""))
    if c.outcome == "changed":
        lines.append("  " + mark(c.edits))
    elif c.outcome == "added" and a.version:
        lines.append(f"  [+{a.version.text}+]")
    elif c.outcome == "removed" and b.version:
        lines.append(f"  [-{b.version.text}-]")
    if c.note:
        lines.append(f"  note: {c.note}")
    lines += [f"  {x.effective_on} {x.path} {x.kind} by {x.source_title}" for x in c.because]
    return "\n".join(lines)


def mark(edits: tuple[Edit, ...], keep: int = 8) -> str:
    """[-removed-] and [+added+] words, with only `keep` unchanged words around them."""
    out = []
    for i, e in enumerate(edits):
        if e.kind != "same":
            sign = "-" if e.kind == "removed" else "+"
            out.append(f"[{sign}{e.text}{sign}]")
            continue
        words = e.text.split()
        first, last = i == 0, i == len(edits) - 1
        if len(words) <= keep * (1 if first or last else 2):
            out.append(e.text)
        else:
            head = [] if first else words[:keep]
            tail = [] if last else words[-keep:]
            out.append(" ".join([*head, "...", *tail]))
    return " ".join(out)
