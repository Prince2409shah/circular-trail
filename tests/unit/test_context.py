"""Phase 2.1: parent paths and contextual text. No database needed."""

from pathlib import Path

import pytest

from circulartrail.ingestion.models import ParsedDocument
from circulartrail.retrieval.context import Clause, ancestor_paths, contextual_text, own_text

INTERIM = Path(__file__).resolve().parents[2] / "data" / "interim"

PARTNERSHIP = "For opening an account of a partnership firm, obtain each of the following:"


def as_map(*clauses: Clause) -> dict[str, Clause]:
    return {c.path: c for c in clauses}


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("16", []),
        ("Introduction", []),
        ("16(a)(ii)", ["16", "16(a)"]),
        ("16(aa)", ["16"]),  # (aa) was inserted between (a) and (b); it is a sibling of (a)
        ("33B(a)", ["33B"]),
        ("Annex I/(A)", ["Annex I"]),  # never "Annex I/"
        ("Annex II/5.1(ii)", ["Annex II", "Annex II/5.1"]),
        ("23(i)#2", ["23"]),
    ],
)
def test_ancestor_paths(path: str, expected: list[str]) -> None:
    assert ancestor_paths(path) == expected


def test_short_clause_gets_its_parents_words() -> None:
    clauses = as_map(
        Clause("31", None, PARTNERSHIP), Clause("31(a)", None, "Registration certificate")
    )
    assert contextual_text("31(a)", clauses) == f"{PARTNERSHIP}\nRegistration certificate"


def test_parents_come_outermost_first_and_siblings_stay_out() -> None:
    clauses = as_map(
        Clause("16(a)(ii)", None, "third"),
        Clause("16(a)", None, "second"),
        Clause("16(aa)", None, "sibling"),
        Clause("16", None, "first"),
    )
    assert contextual_text("16(a)(ii)", clauses) == "first\nsecond\nthird"


def test_heading_is_added_once() -> None:
    assert own_text(Clause("38", "D. Beneficial Owner", "The NBFC shall")) == (
        "D. Beneficial Owner\nThe NBFC shall"
    )
    assert own_text(Clause("3", "Definitions", "Definitions\nIn these")) == "Definitions\nIn these"


def test_missing_or_empty_parent_is_skipped() -> None:
    clauses = as_map(Clause("61", None, ""), Clause("61(a)(i)", None, "leaf"))
    assert contextual_text("61(a)(i)", clauses) == "leaf"


def test_unknown_clause_is_an_error() -> None:
    with pytest.raises(KeyError):
        contextual_text("99", {})


@pytest.mark.parametrize("doc_key", ["md-kyc-2016-current", "nbfc-kyc-2025"])
def test_every_parent_exists_on_the_real_pages(doc_key: str) -> None:
    """The path rule is only right if it never invents a parent that the page lacks."""
    file = INTERIM / f"{doc_key}.json"
    if not file.exists():
        pytest.skip(f"{file.name} not on this machine (git-ignored, ADR-006)")
    doc = ParsedDocument.model_validate_json(file.read_text(encoding="utf-8"))
    paths = {p.path for p in doc.provisions}
    assert {a for p in paths for a in ancestor_paths(p)} <= paths
