"""Find where one clause points at another: "as per paragraph 16 or paragraph 18" (Phase 4.1).

Pure: text in, clause paths out, no database. A reference has up to three parts, inner first:

    sub-clause (xiv) of clause (1) of paragraph 5   ->  5(1)(xiv)
    clauses (5) and (6)          written in 63(7)   ->  63(5), 63(6)
    para 6.2 to 6.5              in Annex II/7(ii)  ->  Annex II/6.2 ... Annex II/6.5

References to other documents ("clause (a) of section 2 of the Aadhaar Act", "paragraph 7 of
the Order") are left out. A label that matches no clause is reported, never guessed.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from circulartrail.retrieval.context import ancestor_paths

_BRACKETS = r"(?:\s?\([a-z0-9]{1,6}\))"
_LABEL = rf"(?:\d+[A-Z]?(?:\.\d+)*{_BRACKETS}*|\([a-z0-9]{{1,6}}\){_BRACKETS}*)"
_SEPARATOR = r"\s*(?:,\s*and\b|,\s*or\b|,|\band\b|\bor\b|\bto\b|&)\s*"
_LIST = rf"{_LABEL}(?:{_SEPARATOR}{_LABEL})*"
_UNIT = r"(?:sub-?\s?clauses?|clauses?|sub-?\s?paragraphs?|paragraphs?|paras?)"
_PART = rf"\b{_UNIT}\s+{_LIST}"

_REFERENCE = re.compile(rf"{_PART}(?:\s+of\s+{_PART})*", re.IGNORECASE)
_ANNEX = re.compile(r"\bAnnex\s+([IVX]+)\b")
_PARTS = re.compile(rf"\b({_UNIT})\s+({_LIST})", re.IGNORECASE)
_LABELS = re.compile(_LABEL, re.IGNORECASE)

# What may follow a reference that stays inside the same document. Any other "of ..." names
# another law: "of the PML Act", "of section 2", "of sub-section (2)", "of the Order".
_FOLLOWED_BY_OF = re.compile(r"\s*of\b", re.IGNORECASE)
_OWN_DOCUMENT = re.compile(
    r"\s*of\s+(?:(?:this|these|the)\s+(?:MD|Master\s+Direction|Directions?)\b|Chapter\b)",
    re.IGNORECASE,
)
_OWN_ORDER = re.compile(r"\s*of\s+this\s+Order\b", re.IGNORECASE)  # inside an annexed Order


@dataclass(frozen=True)
class Reference:
    target_path: str
    evidence: str  # the words that make the reference


@dataclass
class ReferenceScan:
    found: list[Reference] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def find_references(path: str, text: str, paths: Sequence[str]) -> ReferenceScan:
    """References in the wording of clause `path`.

    `paths` holds every clause of the document in document order, which is what gives
    "6.2 to 6.5" a meaning.
    """
    scan = ReferenceScan()
    known = {p: i for i, p in enumerate(paths)}
    # Paragraph numbers written inside an annex count from the start of that annex.
    annex = path.split("/")[0] + "/" if path.startswith("Annex") else ""
    targets: dict[str, str] = {}

    for m in _REFERENCE.finditer(text):
        rest = text[m.end() :]
        own = _OWN_ORDER if annex else _OWN_DOCUMENT
        if _FOLLOWED_BY_OF.match(rest) and not own.match(rest):
            continue
        evidence = " ".join(m.group().split())
        resolved = _resolve(path, annex, m.group(), known, paths)
        if not resolved:
            scan.unresolved.append(evidence)
        for t in resolved:
            targets.setdefault(t, evidence)

    # An annexed Order is another authority's text; its "Annex" is not one of ours.
    if not annex:
        for m in _ANNEX.finditer(text):
            target = f"Annex {m[1]}"
            if target in known:
                targets.setdefault(target, target)
            else:
                scan.unresolved.append(target)

    # A clause is always read together with its parents, so a link to one adds nothing.
    ignored = {path, *ancestor_paths(path)}
    scan.found = [Reference(t, e) for t, e in targets.items() if t not in ignored]
    return scan


def _resolve(
    path: str, annex: str, reference: str, known: dict[str, int], paths: Sequence[str]
) -> list[str]:
    parts = _PARTS.findall(reference)
    # Only the innermost part can be a list; "clauses (a) and (b) of paragraphs 3 and 4" does
    # not say which clause belongs to which paragraph.
    outer = [_LABELS.findall(labels) for _, labels in parts[1:]]
    if any(len(labels) != 1 for labels in outer):
        return []
    prefix = "".join(_squeeze(labels[0]) for labels in reversed(outer))
    _, inner = parts[0]
    is_range = re.search(r"\bto\b", inner) is not None
    labels = [prefix + _squeeze(x) for x in _LABELS.findall(inner)]

    found = []
    for label in labels:
        if label[0].isdigit():
            candidates = [annex + label]
        else:  # "(5)": the nearest level around this clause that has a (5)
            candidates = [parent + label for parent in reversed(ancestor_paths(path))]
        match = next((c for c in candidates if c in known), None)
        if match is None:
            return []  # half a list would hide that something was missed
        found.append(match)
    if is_range and len(found) == 2:
        return _between(found[0], found[1], known, paths)
    return found


def _between(first: str, last: str, known: dict[str, int], paths: Sequence[str]) -> list[str]:
    """Clauses from `first` to `last` on the same level."""
    level = ancestor_paths(first)
    return [p for p in paths[known[first] : known[last] + 1] if ancestor_paths(p) == level]


def _squeeze(label: str) -> str:
    return re.sub(r"\s", "", label)
