"""Relation planning from a parsed page (Phase 1.3): targets and link reconciliation."""

import json
from pathlib import Path

import pytest

from circulartrail.ingestion.models import (
    FootnoteLink,
    ParsedDocument,
    ParsedFootnote,
    ParsedProvision,
)
from circulartrail.ingestion.relations import extract_relations

REF_111 = "Amended vide DOR.AML.REC.111/14.01.001/2023-24 dated April 28, 2023"
INTERIM = Path(__file__).resolve().parents[2] / "data" / "interim"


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


def doc(provisions: list[ParsedProvision], footnotes: list[ParsedFootnote]) -> ParsedDocument:
    return ParsedDocument(
        doc_key="t", source_sha256="0" * 64, title="t", provisions=provisions, footnotes=footnotes
    )


def test_one_footnote_on_two_clauses_gives_two_edges() -> None:
    plan = extract_relations(doc([prov("3", 1, ["1"]), prov("4", 2, ["1"])], [fn("1", REF_111)]))
    assert [e.target_path for e in plan.edges] == ["3", "4"]
    assert plan.counts_by_kind() == {"amended": 1}


def test_footnote_no_clause_carries_is_skipped() -> None:
    plan = extract_relations(doc([prov("3", 1, [])], [fn("1", REF_111)]))
    assert plan.edges == []
    assert "marker" in plan.skipped["1"]


def test_minority_link_is_overruled_and_reported() -> None:
    """Footnote 138: cites REC.111 (Id 12497 elsewhere) but links Id 12042."""
    plan = extract_relations(
        doc(
            [prov("1", 1, ["1"]), prov("2", 2, ["2"]), prov("3", 3, ["138"])],
            [fn("1", REF_111, 12497), fn("2", REF_111, 12497), fn("138", REF_111, 12042)],
        )
    )
    ids = {e.change.number: e.change.source.rbi_id for e in plan.edges if e.change.source}
    assert ids == {"1": 12497, "2": 12497, "138": 12497}
    assert any("footnote 138" in w and "12042" in w for w in plan.warnings)


def test_a_misprinted_number_follows_its_own_link_and_date() -> None:
    """Hypothetical (not on the pages so far): a footnote prints REC.111 but with REC.44's
    date, October 17, 2023, and links REC.44's Id 12549. Date and link outvote the number."""
    odd = "Inserted vide circular DOR.AML.REC.111/14.01.001/2023-24 dated October 17, 2023."
    plan = extract_relations(
        doc(
            [prov("1", 1, ["1"]), prov("2", 2, ["2"]), prov("9", 3, ["9"])],
            [fn("1", REF_111, 12497), fn("2", REF_111, 12497), fn("9", odd, 12549)],
        )
    )
    src = {e.change.number: e.change.source for e in plan.edges}
    assert src["9"] is not None and src["9"].key == "rbi-notification-12549"
    assert src["1"] is not None and src["1"].rbi_id == 12497
    assert any("footnote 9" in w and "slip" in w for w in plan.warnings)


def test_a_tie_records_no_id() -> None:
    plan = extract_relations(
        doc([prov("1", 1, ["1"]), prov("2", 2, ["2"])], [fn("1", REF_111, 5), fn("2", REF_111, 6)])
    )
    assert all(e.change.source and e.change.source.rbi_id is None for e in plan.edges)
    assert any("tie" in w for w in plan.warnings)


def test_every_footnote_is_an_edge_or_skipped() -> None:
    plan = extract_relations(
        doc(
            [prov("1", 1, ["1", "2"])],
            [fn("1", REF_111), fn("2", "See Annex I."), fn("3", REF_111)],
        )
    )
    handled = {e.change.number for e in plan.edges} | set(plan.skipped)
    assert handled == {"1", "2", "3"}


# --- the real KYC page (skips where data/interim was not generated) ----------------------


@pytest.fixture
def kyc() -> ParsedDocument:
    path = INTERIM / "md-kyc-2016-current.json"
    if not path.exists():
        pytest.skip("run the parser first: data/interim/md-kyc-2016-current.json is missing")
    return ParsedDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))


def test_real_page_kind_counts(kyc: ParsedDocument) -> None:
    """Counted from the page: 103 Amended, 55 Inserted, 7 Deleted footnotes."""
    plan = extract_relations(kyc)
    assert len(kyc.footnotes) == 165
    assert plan.counts_by_kind() == {"amended": 103, "inserted": 55, "deleted": 7}


def test_real_page_every_footnote_handled(kyc: ParsedDocument) -> None:
    plan = extract_relations(kyc)
    handled = {e.change.number for e in plan.edges} | set(plan.skipped)
    assert handled == {f.number for f in kyc.footnotes}


def test_real_page_footnote_138_link_is_overruled(kyc: ParsedDocument) -> None:
    """138 has the same number and date as the 60 other REC.111 footnotes; only its link
    (12042) differs, so the link is the slip."""
    plan = extract_relations(kyc)
    e138 = [e for e in plan.edges if e.change.number == "138"]
    assert e138 and all(e.change.source and e.change.source.rbi_id == 12497 for e in e138)
    assert any(w.startswith("footnote 138: links Id 12042") for w in plan.warnings)


def test_real_nbfc_footnote_is_read() -> None:
    path = INTERIM / "nbfc-kyc-2025.json"
    if not path.exists():
        pytest.skip("run the parser first: data/interim/nbfc-kyc-2025.json is missing")
    d = ParsedDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
    plan = extract_relations(d)
    assert plan.skipped == {}
    assert [(e.target_path, e.change.effective_basis) for e in plan.edges] == [
        ("63(9)(iv)", "explicit")
    ]
