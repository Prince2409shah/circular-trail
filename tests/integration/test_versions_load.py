"""Phase 1.4 loads: versions answer as-of questions; clause mapping; both idempotent."""

import hashlib
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from circulartrail.ingestion.corpus import CorpusEntry
from circulartrail.ingestion.load import (
    load_document,
    load_equivalences,
    load_relations,
    load_versions,
)
from circulartrail.ingestion.models import ParsedDocument, ParsedFootnote, ParsedProvision
from circulartrail.storage.models import ProvisionVersion, Relation
from circulartrail.storage.queries import provisions_as_of

pytestmark = pytest.mark.integration

REC_111 = "Amended vide DOR.AML.REC.111/14.01.001/2023-24 dated April 28, 2023"
OLD_5 = "Every RE shall keep records of transactions for a period of five years."
NEW_5 = "Every RE shall keep records of transactions for a period of five years, in digital form."


def prov(
    path: str, i: int, text: str, refs: list[str] | None = None, deleted: bool = False
) -> ParsedProvision:
    return ParsedProvision(
        path=path,
        ordinal=i,
        label=path,
        label_source="text",
        text=text,
        footnote_refs=refs or [],
        is_deleted=deleted,
    )


def page(
    key: str,
    provs: list[ParsedProvision],
    notes: list[ParsedFootnote],
    issued: date,
    as_on: date | None = None,
) -> ParsedDocument:
    return ParsedDocument(
        doc_key=key,
        source_sha256=hashlib.sha256(key.encode()).hexdigest(),
        title=key,
        issued_on=issued,
        updated_as_on=as_on,
        provisions=provs,
        footnotes=notes,
    )


def entry(
    doc_key: str, key: str, role: str = "current", kind: str = "master_direction"
) -> CorpusEntry:
    return CorpusEntry(
        doc_key=doc_key,
        source_url="https://example.invalid/x",
        saved_as=Path(f"{doc_key}.html"),
        retrieved_on=date(2026, 12, 20),
        sha256="0" * 64,
        instrument_key=key,
        regulator="RBI",
        instrument_type=kind,
        role=role,  # type: ignore[arg-type]
    )


def md_pages() -> tuple[ParsedDocument, ParsedDocument]:
    current = page(
        "md",
        [
            prov("1", 1, "These Directions shall be called the KYC Directions, 2016."),
            prov("5", 2, NEW_5, ["1"]),
            prov("6", 3, "Deleted", ["2"], deleted=True),
        ],
        [
            ParsedFootnote(number="1", text=REC_111),
            ParsedFootnote(
                number="2",
                text="Deleted vide amendment dated April 20, 2018. "
                "Deleted portion read as: Small accounts need no address proof.",
            ),
        ],
        date(2016, 2, 25),
        date(2025, 8, 14),
    )
    snapshot = page("md-2018", [prov("4", 1, OLD_5)], [], date(2016, 2, 25), date(2018, 7, 12))
    return current, snapshot


def load_md(session: Session) -> int:
    current, snapshot = md_pages()
    e = entry("md", "rbi-md-kyc-2016")
    md_id = load_document(session, current, e).instrument_id
    load_document(session, snapshot, entry("md-2018", "rbi-md-kyc-2016", role="snapshot"))
    load_relations(session, current, e, md_id)
    load_versions(session, current, md_id, [snapshot])
    return md_id


def texts_on(session: Session, on: date) -> dict[str, str]:
    return {r.path: r.text for r in provisions_as_of(session, "rbi-md-kyc-2016", on)}


def test_as_of_answers_follow_the_amendments(session: Session) -> None:
    load_md(session)
    assert texts_on(session, date(2017, 1, 1)) == {
        "1": "These Directions shall be called the KYC Directions, 2016.",
        "5": OLD_5,  # from the 2018 snapshot, matched by wording (its path there is 4)
        "6": "Small accounts need no address proof.",  # quoted in the deletion footnote
    }
    on_2019 = texts_on(session, date(2019, 1, 1))
    assert "6" not in on_2019 and on_2019["5"] == OLD_5
    assert texts_on(session, date(2024, 1, 1))["5"] == NEW_5


def test_loading_versions_twice_changes_nothing(session: Session) -> None:
    md_id = load_md(session)
    current, snapshot = md_pages()
    before = session.scalar(select(func.count()).select_from(ProvisionVersion))
    again = load_versions(session, current, md_id, [snapshot])
    assert again.provisions_rewritten == 0 and again.provisions_unchanged == 3
    assert session.scalar(select(func.count()).select_from(ProvisionVersion)) == before == 4


def test_clause_mapping_links_new_to_old_once(session: Session) -> None:
    md_id = load_md(session)
    current, _ = md_pages()
    nbfc = page(
        "nbfc",
        [
            prov("12", 1, NEW_5.replace("RE", "NBFC")),
            prov("13", 2, "A clause that has no counterpart in the old text at all."),
        ],
        [],
        date(2025, 11, 28),
    )
    e = entry("nbfc", "rbi-nbfc-kyc-2025", kind="direction")
    nbfc_id = load_document(session, nbfc, e).instrument_id
    r1 = load_equivalences(session, nbfc, nbfc_id, current, md_id)
    r2 = load_equivalences(session, nbfc, nbfc_id, current, md_id)
    assert (r1.mapped, r1.unmapped) == (1, 1) and r2.removed_stale == 0
    rel = session.scalars(select(Relation).where(Relation.relation_type == "EQUIVALENT_TO")).one()
    assert rel.extraction_method == "text_similarity" and rel.confidence == 1.0
    assert rel.effective_on == date(2025, 11, 28)
