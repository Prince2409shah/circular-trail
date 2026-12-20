"""Loading footnote relations (Phase 1.3): idempotent, deduplicated, joined by RBI Id."""

import hashlib
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from circulartrail.ingestion.corpus import CorpusEntry
from circulartrail.ingestion.load import load_document, load_relations
from circulartrail.ingestion.models import (
    FootnoteLink,
    ParsedDocument,
    ParsedFootnote,
    ParsedProvision,
)
from circulartrail.storage.models import Instrument, Relation
from circulartrail.storage.queries import amendment_chain

pytestmark = pytest.mark.integration

REF_111 = "Amended vide DOR.AML.REC.111/14.01.001/2023-24 dated October 17, 2023"
REF_46 = "Inserted vide DOR.AML.REC.46/14.01.001/2021-22 dated May 10, 2021"


def prov(path: str, ordinal: int, refs: list[str]) -> ParsedProvision:
    return ParsedProvision(
        path=path, ordinal=ordinal, label=path, label_source="text", text="x", footnote_refs=refs
    )


def fn(number: str, text: str, link_id: int | None = None) -> ParsedFootnote:
    links = (
        [FootnoteLink(text="c", href=f"https://x/?Id={link_id}", circular_id=link_id)]
        if link_id
        else []
    )
    return ParsedFootnote(number=number, text=text, links=links)


def page(
    doc_key: str, provisions: list[ParsedProvision], notes: list[ParsedFootnote]
) -> ParsedDocument:
    return ParsedDocument(
        doc_key=doc_key,
        source_sha256=hashlib.sha256(doc_key.encode()).hexdigest(),
        title=doc_key,
        provisions=provisions,
        footnotes=notes,
    )


def entry(
    doc_key: str, key: str, url: str = "https://example.invalid/x", role: str = "current"
) -> CorpusEntry:
    return CorpusEntry(
        doc_key=doc_key,
        source_url=url,
        saved_as=Path(f"{doc_key}.html"),
        retrieved_on=date(2026, 12, 20),
        sha256="0" * 64,
        instrument_key=key,
        regulator="RBI",
        instrument_type="master_direction",
        role=role,  # type: ignore[arg-type]
    )


def kyc_like() -> ParsedDocument:
    return page(
        "md",
        [prov("3", 1, ["1"]), prov("4", 2, ["2", "3"]), prov("5", 3, ["4"])],
        [
            fn("1", REF_111, 12497),
            fn("2", REF_46, 12100),
            # footnotes 120/121 on the real page: the same change noted twice on one clause
            fn("3", REF_46, 12100),
            fn("4", "Inserted vide Gazette Notification G.S.R. 538(E) dated June 1, 2017"),
        ],
    )


def load(session: Session, d: ParsedDocument, e: CorpusEntry) -> int:
    r = load_document(session, d, e)
    load_relations(session, d, e, r.instrument_id)
    return r.instrument_id


def relation_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Relation)) or 0


def test_footnotes_become_clause_level_edges(session: Session) -> None:
    d, e = kyc_like(), entry("md", "rbi-md-kyc-2016")
    md_id = load_document(session, d, e).instrument_id
    result = load_relations(session, d, e, md_id)
    assert result.edges_planned == 4
    assert result.edges_written == 3  # footnotes 2 and 3 are one edge
    rows = session.scalars(select(Relation)).all()
    assert len(rows) == 3
    assert all(r.target_provision_id is not None and r.target_instrument_id == md_id for r in rows)
    assert {r.change_kind for r in rows} == {"amended", "inserted"}
    gsr = session.scalars(
        select(Instrument).where(Instrument.instrument_key == "goi-gsr-538e")
    ).one()
    assert (gsr.regulator, gsr.instrument_type) == ("GOI", "gazette_notification")


def test_loading_relations_twice_changes_nothing(session: Session) -> None:
    d, e = kyc_like(), entry("md", "rbi-md-kyc-2016")
    load(session, d, e)
    before = (relation_count(session), session.scalar(select(func.count()).select_from(Instrument)))
    load(session, d, e)
    after = (relation_count(session), session.scalar(select(func.count()).select_from(Instrument)))
    assert before == after == (3, 4)


def test_snapshot_pages_write_no_relations(session: Session) -> None:
    d, e = kyc_like(), entry("md", "rbi-md-kyc-2016", role="snapshot")
    load(session, d, e)
    assert relation_count(session) == 0


def test_footnote_link_finds_a_loaded_page_by_rbi_id(session: Session) -> None:
    """C's footnote links to Id 13236, which is page D: one instrument, not a placeholder."""
    amend_url = "https://rbi.org.in/Scripts/NotificationUser.aspx?Id=13236&Mode=0"
    amend = page("amend", [prov("1", 1, [])], [])
    amend_id = load(session, amend, entry("amend", "rbi-nbfc-kyc-amend", amend_url))
    direction = page(
        "dir",
        [prov("7", 1, ["1"])],
        [fn("1", "Amended vide DOR.AML.REC.9/14.01.001/2025-26 dated December 29, 2025", 13236)],
    )
    load(session, direction, entry("dir", "rbi-nbfc-kyc-2025"))
    rel = session.scalars(select(Relation)).one()
    assert rel.source_instrument_id == amend_id
    assert session.get(Instrument, amend_id).rbi_id == 13236  # type: ignore[union-attr]


def test_amendment_chain_lists_the_footnote_sources_in_date_order(session: Session) -> None:
    load(session, kyc_like(), entry("md", "rbi-md-kyc-2016"))
    chain = amendment_chain(session, "rbi-md-kyc-2016")
    dates = [row.effective_on for row in chain]
    assert None not in dates
    assert dates == sorted(d for d in dates if d is not None)
    assert len(chain) == 3
