"""Rule-by-rule tests of the RBI parser on small synthetic pages (no real RBI files needed).

new_style.html mimics the 2025 Directions: numbers and labels typed in the text.
old_style.html mimics the 2016 Master Direction: <ol> lists without labels, footnote
markers glued to paragraph numbers, annexes, deleted paragraphs.
"""

from datetime import date
from pathlib import Path

import pytest

from circulartrail.ingestion.html_rbi import Block, PageStructureError, read_page
from circulartrail.ingestion.models import ParsedDocument, ParsedProvision
from circulartrail.ingestion.parse import parse_file, parse_html
from circulartrail.ingestion.segment import Level, resolve_style, to_alpha, to_roman

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rbi"


@pytest.fixture(scope="module")
def new() -> ParsedDocument:
    return parse_file(FIXTURES / "new_style.html", "new")


@pytest.fixture(scope="module")
def old() -> ParsedDocument:
    return parse_file(FIXTURES / "old_style.html", "old")


def by_path(doc: ParsedDocument) -> dict[str, ParsedProvision]:
    return {p.path: p for p in doc.provisions}


# --- page level ----------------------------------------------------------------------------


def test_metadata_is_read_from_the_letterhead(new: ParsedDocument) -> None:
    assert new.title == "Sample Directions, 2025"
    assert new.updated_as_on == date(2025, 12, 29)
    assert new.issued_on == date(2025, 11, 28)
    assert new.reference_lines[0].startswith("RBI/DOR/2025-26/361")


def test_text_outside_the_body_cell_is_ignored(new: ParsedDocument) -> None:
    assert all("Not part of the regulation" not in p.text for p in new.provisions)


def test_page_without_body_cell_is_rejected() -> None:
    with pytest.raises(PageStructureError):
        read_page(b"<html><body><p>1. hello</p></body></html>")


def test_ordinals_are_document_order(new: ParsedDocument) -> None:
    assert [p.ordinal for p in new.provisions] == list(range(1, len(new.provisions) + 1))


def test_parsing_is_deterministic() -> None:
    html = (FIXTURES / "old_style.html").read_bytes()
    assert parse_html(html, "x") == parse_html(html, "x")


# --- numbering -----------------------------------------------------------------------------


def test_stray_number_in_introduction_is_not_a_paragraph(new: ParsedDocument) -> None:
    assert new.top_level_numbers() == ["1", "2", "5", "10", "63"]
    assert "2. Accordingly" in by_path(new)["Introduction"].text


def test_sup_marker_is_removed_before_reading_the_number(old: ParsedDocument) -> None:
    """<sup>6</sup>5A. must give paragraph 5A citing footnote 6, not paragraph 65A."""
    paths = by_path(old)
    assert "5A" in paths and "65A" not in paths
    assert paths["5A"].footnote_refs == ["6"]
    assert paths["11A"].footnote_refs == ["7"]


def test_inserted_and_undotted_numbers(old: ParsedDocument) -> None:
    expected = ["1", "2", "3", "4", "5", "5A", "10", "11A", "15", "18", "24", "25", "33A", "74"]
    assert old.top_level_numbers() == expected


def test_nested_labels_build_paths(new: ParsedDocument) -> None:
    paths = by_path(new)
    assert paths["5(1)(iv)(a)"].text.startswith("Where the customer is a company")
    assert paths["5(1)(v)"].text.startswith("\u2018Certified Copy")


def test_i_after_h_is_a_letter(new: ParsedDocument) -> None:
    assert "5(2)(i)" in by_path(new)
    assert by_path(new)["5(2)(i)"].text.startswith("Ordering RE")
    assert "5(2)(h)(i)" not in by_path(new)


def test_i_with_no_letters_open_is_roman(new: ParsedDocument) -> None:
    assert "63(9)(i)" in by_path(new)
    assert "63(9)(ii)" in by_path(new)


def test_number_followed_by_label_on_the_same_line(old: ParsedDocument) -> None:
    paths = by_path(old)
    assert paths["4"].text == ""
    assert paths["4(a)"].text == "There shall be a KYC policy."
    assert paths["4(b)"].footnote_refs == ["5"]


def test_dot_and_bare_roman_labels(old: ParsedDocument) -> None:
    paths = by_path(old)
    assert paths["3(a)(i)"].text.startswith("\u201cAadhaar")
    assert paths["3(a)(xi)"].text.startswith("\u201cGroup")


def test_label_form_separates_levels(old: ParsedDocument) -> None:
    """(a) and a. are different levels: a. under xviii. must not close (a)."""
    paths = by_path(old)
    assert paths["3(a)(xviii)(a)"].text.startswith("Where the customer is a company")
    assert paths["3(a)(xviii)(a)(2)"].label_source == "synthesised"
    assert paths["3(a)(xviii)(b)"].text.startswith("Where the customer is a partnership")
    assert paths["3(a)(xix)"].text.startswith("\u201cCertified Copy")
    assert paths["3(b)(i)"].text.startswith("\u201cCustomer")


def test_heading_label_after_plain_text_starts_a_new_group(old: ParsedDocument) -> None:
    """'...adhere to the following:' then 'a) V-CIP Infrastructure' gives 18(a), not 18(ii)(a)."""
    paths = by_path(old)
    assert paths["18(a)"].text == "V-CIP Infrastructure"
    assert paths["18(a)(ii)"].text.startswith("The RE shall ensure end-to-end")
    assert paths["18(b)(i)(a)"].label_source == "synthesised"
    assert paths["18(b)(ii)"].text.startswith("Disruption")
    assert "18(ii)(a)" not in paths


def test_items_wrapped_in_a_span_are_still_items(old: ParsedDocument) -> None:
    """RBI colours amended items as <ol><li/><span><li/></span></ol>; keep them as items."""
    paths = by_path(old)
    assert paths["24(ii)"].text == "The account shall be monitored."
    assert paths["24(ii)"].footnote_refs == ["7"]
    assert paths["24(iii)"].text.startswith("The relaxation")


def test_second_list_sharing_a_label_is_flagged(old: ParsedDocument) -> None:
    assert by_path(old)["24(i)#2"].text == "nine"
    assert "two lists share the label '24(i)'; stored as 24(i)#2" in old.warnings


def test_lettered_head_inside_a_paragraph_is_a_clause(old: ParsedDocument) -> None:
    """'B. Responsibilities ...' followed by 'i. Ordering RE:' is 25(B), not a section."""
    paths = by_path(old)
    assert paths["25(A)(ii)"].text.startswith("Domestic")
    assert paths["25(B)(i)(a)"].label_source == "synthesised"
    assert paths["25(B)(ii)"].text == "Beneficiary RE:"
    assert paths["25(C)(i)"].heading == "Obligations in respect of unregulated entities"


# --- lists, continuations, headings --------------------------------------------------------


def test_ol_items_get_synthesised_labels(old: ParsedDocument) -> None:
    paths = by_path(old)
    assert paths["1(a)"].label_source == "synthesised"
    assert paths["1(b)"].text == "They come into effect today."
    assert paths["2(b)(ii)"].label == "ii"


def test_text_after_a_list_returns_to_the_list_owner(old: ParsedDocument) -> None:
    assert "Provided that this rule" in by_path(old)["2(b)"].text
    assert "Provided that" not in by_path(old)["2(b)(ii)"].text


def test_explanations_and_bullets_continue_the_clause(new: ParsedDocument) -> None:
    text = by_path(new)["5(1)(iv)(a)"].text
    assert "Explanation: For the purpose" in text
    assert "\u2022 \u2018Control\u2019 includes" in text


def test_list_items_are_not_read_twice(old: ParsedDocument) -> None:
    assert by_path(old)["1(a)"].text.count("Sample Directions") == 1


def test_headings(new: ParsedDocument, old: ParsedDocument) -> None:
    assert by_path(new)["10"].heading == "Risk Assessment by the NBFC:"
    assert by_path(new)["1"].heading == "A. Short Title and Commencement"
    assert by_path(old)["2"].heading == "Applicability"


def test_chapters_are_recorded(new: ParsedDocument, old: ParsedDocument) -> None:
    assert by_path(new)["1"].chapter == "Chapter I"
    assert by_path(new)["5"].chapter == "Chapter II"
    assert by_path(old)["74"].chapter == "Chapter XI"


def test_signature_ends_the_body(new: ParsedDocument) -> None:
    assert all("Veena" not in p.text for p in new.provisions)


# --- deleted, annexes, footnotes -----------------------------------------------------------


def test_deleted_paragraphs_are_kept_and_flagged(old: ParsedDocument) -> None:
    paths = by_path(old)
    assert paths["15"].is_deleted and paths["3(a)(xvii)"].is_deleted
    assert not paths["33A"].is_deleted


def test_annexes_restart_numbering(old: ParsedDocument) -> None:
    paths = by_path(old)
    assert paths["Annex I"].heading == "Digital KYC Process"
    assert paths["Annex I/(A)"].text.startswith("The RE shall develop")
    assert paths["Annex II/1"].annex == "II"
    assert "Annex II/11.3" in paths
    assert "1" in paths and paths["1"].annex is None


def test_tables_are_kept_as_text(old: ParsedDocument) -> None:
    assert "PAN | Mandatory" in by_path(old)["Annex II/2"].text


def test_footnotes_matched_by_number_with_links(new: ParsedDocument, old: ParsedDocument) -> None:
    assert [f.number for f in old.footnotes] == [str(n) for n in range(1, 9)]
    assert old.footnotes[0].links[0].circular_id == 12497
    assert new.footnotes[0].links[0].circular_id == 13236
    assert by_path(new)["63(9)(ii)"].footnote_refs == ["1"]


def test_footnote_continuation_paragraphs_are_joined(old: ParsedDocument) -> None:
    assert "The old wording of the group clause" in old.footnotes[4].text


def test_no_warnings_on_clean_pages(new: ParsedDocument, old: ParsedDocument) -> None:
    assert new.warnings == []
    assert old.warnings == ["two lists share the label '24(i)'; stored as 24(i)#2"]


def test_unknown_footnote_marker_is_a_warning() -> None:
    html = (FIXTURES / "new_style.html").read_bytes().replace(b'#F1">1<', b'#F1">9<')
    doc = parse_html(html, "x")
    assert "footnote marker 9 has no footnote" in doc.warnings


# --- helpers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("token", "stack", "expected"),
    [
        ("i", [Level("alpha", "h")], "alpha"),
        ("i", [], "roman"),
        ("i", [Level("roman", "iv"), Level("alpha", "c")], "roman"),
        ("v", [Level("roman", "iv"), Level("alpha", "d")], "roman"),
        ("v", [Level("alpha", "u")], "alpha"),
        ("x", [Level("roman", "ix")], "roman"),
        ("ii", [], "roman"),
        ("c", [], "alpha"),
        ("12", [], "arabic"),
        ("1A", [], "arabic"),
        ("A", [], "upper"),
    ],
)
def test_resolve_style(token: str, stack: list[Level], expected: str) -> None:
    assert resolve_style(token, stack) == expected


def test_label_generators() -> None:
    assert [to_roman(n) for n in (1, 4, 9, 14, 19, 40)] == ["i", "iv", "ix", "xiv", "xix", "xl"]
    assert [to_alpha(n) for n in (1, 26, 27, 28)] == ["a", "z", "aa", "bb"]


def test_block_defaults() -> None:
    assert Block("p").refs == []
