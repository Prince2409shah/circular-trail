"""Phase 4.1: references between clauses. The sentences are from the RBI pages."""

import pytest

from circulartrail.graph.references import find_references

PATHS = [
    "3", "3(a)", "3(a)(x)", "3(a)(xiv)", "5", "5(1)", "5(1)(x)", "5(1)(xiv)",
    "13", "13(b)", "13(e)", "13(f)", "16", "16(a)", "16(c)", "16(c)(i)", "18", "38", "38(c)",
    "63", "63(5)", "63(6)", "63(7)", "69", "69(1)", "69(1)(i)", "69(1)(iii)", "69(1)(iv)",
    "69(2)", "69(2)(i)", "69(2)(i)(a)", "Annex II", "Annex II/6", "Annex II/6.2", "Annex II/6.3",
    "Annex II/6.4", "Annex II/7", "Annex II/7(ii)", "Annex IV",
]  # fmt: skip


def targets(path: str, text: str) -> list[str]:
    return [r.target_path for r in find_references(path, text, PATHS).found]


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        ("18", "CDD as per paragraph 16 or paragraph 38 shall be carried out", ["16", "38"]),
        ("38", "proof of address, as defined in paragraph 3(a)(xiv),", ["3(a)(xiv)"]),
        ("38", "sub-clause (xiv) of clause (1) of paragraph 5 or the", ["5(1)(xiv)"]),
        (
            "18",
            "as specified in clauses (b), (e) and (f) of paragraph 13 of this MD.",
            ["13(b)", "13(e)", "13(f)"],
        ),
        ("16(c)(i)", "Aadhaar number under clause (a) above to a bank", ["16(a)"]),
        ("63(7)", "dates as per clauses (5) and (6), respectively", ["63(5)", "63(6)"]),
        (
            "69(2)(i)(a)",
            "transactions as per sub-clauses (iii) and (iv) of clause (1) above}",
            ["69(1)(iii)", "69(1)(iv)"],
        ),
        (
            "Annex II/7(ii)",
            "the procedure as laid down in the paragraphs 6.2 to 6.4 above.",
            ["Annex II/6.2", "Annex II/6.3", "Annex II/6.4"],
        ),
        ("38", "documents as detailed in Annex IV will be submitted", ["Annex IV"]),
        ("5", "as required under paragraph 38(c) of the Master Direction ibid", ["38(c)"]),
    ],
)
def test_references_inside_the_document(path: str, text: str, expected: list[str]) -> None:
    assert targets(path, text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "assigned to it in clause (a) of section 2 of the Aadhaar Act",
        "shall be observed as per paragraph 7 of the Order.",
        "clause (a) or (b) of sub-section (2) of Section 12A of the WMD Act",
        "a termination clause is available in their agreement",
        "for the purpose of this paragraph includes use of digital channels",
    ],
)
def test_other_laws_are_not_our_clauses(text: str) -> None:
    scan = find_references("16(c)(i)", text, [*PATHS, "7", "16(c)(a)"])
    assert (scan.found, scan.unresolved) == ([], [])


def test_paragraph_numbers_in_an_annex_count_inside_the_annex() -> None:
    """Annex IV quotes an old circular's paragraph 13(b), which is not our paragraph 13(b)."""
    scan = find_references("Annex IV", "DBOD.57 - Paragraph 13(b)", PATHS)
    assert (scan.found, scan.unresolved) == ([], ["Paragraph 13(b)"])


def test_an_unknown_label_is_reported_and_not_guessed() -> None:
    scan = find_references("63(7)", "as per clauses (5) and (10) above", PATHS)
    assert (scan.found, scan.unresolved) == ([], ["clauses (5) and (10)"])


def test_links_to_the_clause_itself_or_its_parents_are_left_out() -> None:
    assert targets("16(c)(i)", "paragraph 16 and paragraph 16(c)(i) and paragraph 18") == ["18"]
