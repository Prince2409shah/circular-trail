"""Give each clause the text of its parents, so it makes sense on its own (Phase 2.1).

Clause 31(a) of the 2016 KYC Direction says only "Registration certificate". That it is about
a partnership firm is written in clause 31. Search compares a question with one text at a
time, so the text we index for 31(a) must include what clause 31 says.

Pure functions on purpose: no database and no search library, so they are easy to test.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Clause:
    path: str  # e.g. "16(a)(ii)"
    heading: str | None
    text: str


def ancestor_paths(path: str) -> list[str]:
    """Return the paths of all parents, outermost first: "16(a)(ii)" -> ["16", "16(a)"].

    "/" and "(" each start a deeper level, so every parent is a prefix ending just before one.
    In "Annex I/(A)" they touch: the "(" right after "/" opens the same level, not another.
    """
    return [
        path[:i]
        for i, char in enumerate(path)
        if char == "/" or (char == "(" and i > 0 and path[i - 1] != "/")
    ]


def own_text(clause: Clause) -> str:
    """Return heading and text as one string, without repeating the heading.

    The parser keeps a heading inside the text on some pages and apart from it on others.
    """
    if clause.heading and not clause.text.startswith(clause.heading):
        return f"{clause.heading}\n{clause.text}".strip()
    return clause.text.strip()


def contextual_text(path: str, clauses: Mapping[str, Clause]) -> str:
    """Return the parents' text, outermost first, followed by the clause's own text.

    `clauses` maps path -> clause and must hold the wording of ONE date. Mixing dates would
    build a text that was never in force.

    A missing or empty parent is skipped: some periods have no known wording, and context
    only helps search. A missing `path` itself is a caller's bug and raises KeyError.
    """
    clause = clauses[path]
    parents = [clauses[p] for p in ancestor_paths(path) if p in clauses]
    parts = [own_text(c) for c in (*parents, clause)]
    return "\n".join(part for part in parts if part)
