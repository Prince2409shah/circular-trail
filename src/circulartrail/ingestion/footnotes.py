"""Read one RBI footnote and say what change it records (Phase 1.3).

A footnote on a consolidated Master Direction looks like

    Amended vide DOR.AML.REC.111/14.01.001/2023-24 dated October 17, 2023

which says: the circular DOR.AML.REC.111/2023-24 amended the clause carrying this footnote,
on (or from) October 17, 2023. This module turns that sentence into a FootnoteChange.

It is pure: text in, data out, no database and no page. Everything it is unsure about goes
into `warnings` or `skip_reason`, never into a silent guess.

The source document is identified, in order of preference, by:

1. an RBI reference number (DOR/DBR.AML...14.01.001/YYYY-YY), normalised so that
   "REC. 46", "REC.No.15" and "BC.No.27" spellings all map to one key;
2. a Gazette notification number, G.S.R. 538(E), issued by the Government of India;
3. "amendment dated <date>" with no number: an unnamed RBI amendment of that date;
4. the Id in the footnote's link, when the text names nothing usable.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from circulartrail.ingestion.html_rbi import parse_date
from circulartrail.ingestion.models import ParsedFootnote

ChangeKind = Literal["amended", "inserted", "deleted"]
RelationType = Literal["AMENDS", "WITHDRAWS"]
SourceType = Literal["circular", "amendment", "gazette_notification"]
DateBasis = Literal["explicit", "inferred", "uncertain"]

# The verb must open the footnote: "Amended vide", "Inserted vide", "Deleted vide". Newer
# pages put the date the change took effect between them: "Inserted with effect from
# December 29, 2025 vide ..." (the 2025 NBFC Direction). That date is explicit, so it wins.
_VERB = re.compile(
    r"^\s*(Amended|Inserted|Deleted)"
    r"(?:\s+with\s+effect\s+from\s+(.{0,40}?\d{4}))?"
    r"\s+vide\b",
    re.IGNORECASE,
)

# RBI reference numbers, as spelt on the KYC page. Spaces may appear around any dot or slash,
# "BC"/"REC" and "No." are optional, and the serial can be missing (B footnote 6:
# "DBR. AML. BC. No. /14.01.001/2017-18").
_RBI_REF = re.compile(
    r"\b(DOR|DBR)\s*\.\s*AML\s*\.\s*"
    r"(?:(BC|REC)\s*\.\s*)?"
    r"(?:No\s*\.\s*)?"
    r"(\d+)?\s*/\s*14\s*\.\s*01\s*\.\s*001\s*/\s*(\d{4})\s*-\s*(\d{2})",
    re.IGNORECASE,
)
_GSR = re.compile(r"\bG\s*\.?\s*S\s*\.?\s*R\s*\.?\s*(\d+)\s*\(\s*E\s*\)", re.IGNORECASE)
_UNNAMED_AMENDMENT = re.compile(r"\bamendment\s+dated\b", re.IGNORECASE)
# "dated October 17, 2023": the date that belongs to the cited document. Taking the first
# date after "dated" avoids picking up a date quoted inside the old wording.
_DATED = re.compile(r"\bdated\s+(.{0,40})", re.IGNORECASE)
# Words that mean the change moved or merged text: the target is not simply "this clause".
_RESTRUCTURE = re.compile(r"\b(consolidated|shifted|renumbered|merged)\b", re.IGNORECASE)

_NO_VERB = "does not start with Amended/Inserted/Deleted [with effect from <date>] vide"
_NO_SOURCE = "names no circular, gazette notification or dated amendment, and has no link"

_RELATION: dict[str, RelationType] = {
    "amended": "AMENDS",
    "inserted": "AMENDS",
    "deleted": "WITHDRAWS",
}


@dataclass(frozen=True)
class SourceRef:
    """Who made the change, as far as the footnote text and link tell us."""

    key: str  # instrument_key, e.g. "rbi-circ-dor-aml-rec-111-2023-24"
    reference: str  # human form, e.g. "DOR.AML.REC.111/14.01.001/2023-24"
    regulator: Literal["RBI", "GOI"]
    instrument_type: SourceType
    rbi_id: int | None  # from the footnote's link, if any


@dataclass(frozen=True)
class FootnoteChange:
    """What one footnote says happened. `skip_reason` set means: no relation from this one."""

    number: str
    text: str
    change_kind: ChangeKind | None = None
    relation_type: RelationType | None = None
    source: SourceRef | None = None
    effective_on: date | None = None
    effective_basis: DateBasis | None = None
    issued_on: date | None = None  # the "dated ..." of the cited document
    warnings: list[str] = field(default_factory=list)
    skip_reason: str | None = None


def normalise_rbi_reference(text: str) -> tuple[str, str] | None:
    """Return (canonical reference, instrument_key) for the first RBI reference in `text`.

    >>> normalise_rbi_reference("vide DOR.AML.REC. 46 /14.01.001/2021-22 dated")
    ('DOR.AML.REC.46/14.01.001/2021-22', 'rbi-circ-dor-aml-rec-46-2021-22')

    A missing serial gives the key a "no-serial" part, so that two different unnumbered
    circulars of one year would still collide: callers must add the date to tell them apart.
    """
    m = _RBI_REF.search(text)
    if not m:
        return None
    dept, kind, serial, year, yy = m.groups()
    dept = dept.upper()
    kind = (kind or "").upper()
    year_range = f"{year}-{yy}"
    middle = f"{kind}." if kind else ""
    # A missing serial stays visible as "No." so a reader sees the page left it blank.
    canonical = f"{dept}.AML.{middle}{serial or 'No.'}/14.01.001/{year_range}"
    key_parts = ["rbi-circ", dept.lower(), "aml"]
    if kind:
        key_parts.append(kind.lower())
    key_parts.append(serial or "no-serial")
    key_parts.append(year_range)
    return canonical, "-".join(key_parts)


def cited_date(text: str) -> date | None:
    """The date after the first "dated", or None when it is missing or malformed."""
    m = _DATED.search(text)
    return parse_date(m[1]) if m else None


def read_footnote(note: ParsedFootnote) -> FootnoteChange:
    """Classify one footnote. Never raises on odd wording: odd wording becomes a skip_reason."""
    text = note.text
    verb = _VERB.match(text)
    if not verb:
        return FootnoteChange(
            number=note.number,
            text=text,
            skip_reason=_NO_VERB,
        )
    kind: ChangeKind = verb[1].lower()  # type: ignore[assignment]
    warnings: list[str] = []

    link_ids = sorted({link.circular_id for link in note.links if link.circular_id is not None})
    if len(link_ids) > 1:
        warnings.append(f"footnote links to several notifications: {link_ids}")
    rbi_id = link_ids[0] if len(link_ids) == 1 else None

    # Only the first line names the source; later lines quote old wording, which may itself
    # cite other circulars and dates.
    head = text.split("\n", 1)[0]
    when = cited_date(head)
    source = _source(head, when, rbi_id)
    if source is None:
        return FootnoteChange(
            number=note.number,
            text=text,
            change_kind=kind,
            warnings=warnings,
            skip_reason=_NO_SOURCE,
        )
    if source.regulator == "GOI" and rbi_id is not None:
        warnings.append("gazette notification footnote also links to an RBI page; link ignored")

    if _DATED.search(head) and when is None:
        warnings.append("has 'dated' but the date could not be read; effective_on left empty")
    effective_on, basis = _effective(verb[2], when, warnings)
    if m := _RESTRUCTURE.search(text):
        warnings.append(f"says text was {m[1].lower()}: target clause may not be this one alone")

    return FootnoteChange(
        number=note.number,
        text=text,
        change_kind=kind,
        relation_type=_RELATION[kind],
        source=source,
        effective_on=effective_on,
        effective_basis=basis,
        issued_on=when,
        warnings=warnings,
    )


def _effective(
    wef: str | None, issued: date | None, warnings: list[str]
) -> tuple[date | None, DateBasis]:
    """Pick the date the change took effect, and say how sure we are.

    "with effect from <date>" is stated by RBI: explicit. Otherwise the footnote only gives the
    circular's issue date; until the circular itself is read we do not know the change took
    effect that day, so the basis is "inferred". No readable date at all: "uncertain".
    """
    if wef is not None:
        if (stated := parse_date(wef)) is not None:
            return stated, "explicit"
        warnings.append(f"'with effect from {wef}' could not be read; using the issue date")
    return issued, "inferred" if issued else "uncertain"


def _source(head: str, when: date | None, rbi_id: int | None) -> SourceRef | None:
    if ref := normalise_rbi_reference(head):
        canonical, key = ref
        if "-no-serial-" in key and when:
            key = f"{key}-{when.isoformat()}"
        return SourceRef(key, canonical, "RBI", "circular", rbi_id)
    if m := _GSR.search(head):
        number = m[1]
        return SourceRef(
            f"goi-gsr-{number}e", f"G.S.R. {number}(E)", "GOI", "gazette_notification", None
        )
    if _UNNAMED_AMENDMENT.search(head) and when:
        return SourceRef(
            f"rbi-amendment-{when.isoformat()}",
            f"RBI amendment dated {when:%B} {when.day}, {when.year}",
            "RBI",
            "amendment",
            rbi_id,
        )
    if rbi_id is not None:
        return SourceRef(
            f"rbi-notification-{rbi_id}", f"RBI notification Id {rbi_id}", "RBI", "circular", rbi_id
        )
    return None
