"""Acceptance checks on the 4 saved RBI pages (the Phase 1.2 gate, criteria 1 to 3).

The pages are git-ignored (ADR-006), so these tests skip in CI and on any machine that has
not saved them. Expected values were counted by hand from the pages.
"""

from pathlib import Path

import pytest

from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.parse import parse_file

RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "rbi"


def _numbers(*parts: object) -> list[str]:
    out: list[str] = []
    for part in parts:
        out.extend(str(n) for n in part) if isinstance(part, range) else out.append(str(part))
    return out


EXPECTED = {
    "md-kyc-2016-current": {
        "file": "md-kyc-2016-current.html",
        "top": _numbers(
            range(1, 6),
            "5A",
            "5B",
            range(6, 12),
            "11A",
            range(12, 33),
            "33A",
            "33B",
            range(34, 47),
            "46A",
            range(47, 54),
            "53A",
            "53B",
            54,
            "54A",
            55,
            "55A",
            range(56, 75),
        ),
        "footnotes": 165,
        "deleted": {"15", "19", "20", "21", "22", "71", "3(a)(xvii)"},
    },
    "md-kyc-2016-asof-2018-07-12": {
        "file": "md-kyc-2016-asof-2018-07-12.html",
        "top": _numbers(range(1, 34), "33A", range(34, 76)),
        "footnotes": 33,
        "deleted": {"18", "19", "20", "21", "22", "25"},
    },
    "nbfc-kyc-2025": {
        "file": "nbfc-kyc-2025.html",
        "top": _numbers(range(1, 77)),
        "footnotes": 1,
        "deleted": set(),
    },
    "nbfc-kyc-2025-amend-2025-12-29": {
        "file": "nbfc-kyc-2025-amend-2025-12-29.html",
        "top": _numbers(range(2, 5)),
        "footnotes": 0,
        "deleted": set(),
    },
}


@pytest.fixture(scope="module", params=sorted(EXPECTED))
def case(request: pytest.FixtureRequest) -> tuple[str, ParsedDocument]:
    key = request.param
    path = RAW / str(EXPECTED[key]["file"])
    if not path.exists():
        pytest.skip(f"{path.name} not saved on this machine")
    return key, parse_file(path, key)


def test_top_level_numbers_match(case: tuple[str, ParsedDocument]) -> None:
    key, doc = case
    assert doc.top_level_numbers() == EXPECTED[key]["top"]


def test_footnote_count(case: tuple[str, ParsedDocument]) -> None:
    key, doc = case
    assert len(doc.footnotes) == EXPECTED[key]["footnotes"]


def test_every_marker_resolves(case: tuple[str, ParsedDocument]) -> None:
    _, doc = case
    assert [w for w in doc.warnings if w.startswith("footnote marker")] == []


def test_deleted_paragraphs_are_flagged(case: tuple[str, ParsedDocument]) -> None:
    key, doc = case
    expected = EXPECTED[key]["deleted"]
    assert isinstance(expected, set)
    assert expected <= {p.path for p in doc.provisions if p.is_deleted}


def test_main_body_has_no_duplicate_text_labels(case: tuple[str, ParsedDocument]) -> None:
    """A '#2' path on a label typed in the text means the nesting went wrong.

    '#2' on a synthesised label is allowed: the page itself has two lists sharing a label.
    """
    _, doc = case
    bad = [
        p.path
        for p in doc.provisions
        if p.annex is None and "#" in p.path and p.label_source == "text"
    ]
    assert bad == []


def test_known_shared_list_labels(case: tuple[str, ParsedDocument]) -> None:
    key, doc = case
    shared = [p.path for p in doc.provisions if p.annex is None and "#" in p.path]
    assert shared == (["23(i)#2"] if key == "md-kyc-2016-current" else [])
