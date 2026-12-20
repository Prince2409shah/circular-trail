"""Footnote reader (Phase 1.3). Wording copied from footnotes on the KYC Master Direction."""

from datetime import date

import pytest

from circulartrail.ingestion.footnotes import normalise_rbi_reference, read_footnote
from circulartrail.ingestion.models import FootnoteLink, ParsedFootnote


def note(text: str, number: str = "1", ids: tuple[int, ...] = ()) -> ParsedFootnote:
    links = [
        FootnoteLink(text="circular", href=f"https://rbi.org.in/x.aspx?Id={i}", circular_id=i)
        for i in ids
    ]
    return ParsedFootnote(number=number, text=text, links=links)


@pytest.mark.parametrize(
    ("raw", "canonical", "key"),
    [
        (
            "DOR.AML.REC.111/14.01.001/2023-24",
            "DOR.AML.REC.111/14.01.001/2023-24",
            "rbi-circ-dor-aml-rec-111-2023-24",
        ),
        # a space before the serial and before the slash
        (
            "DOR.AML.REC. 46 /14.01.001/2021-22",
            "DOR.AML.REC.46/14.01.001/2021-22",
            "rbi-circ-dor-aml-rec-46-2021-22",
        ),
        (
            "DOR.AML.REC.49 /14.01.001/2021-22",
            "DOR.AML.REC.49/14.01.001/2021-22",
            "rbi-circ-dor-aml-rec-49-2021-22",
        ),
        # "No." is noise: REC.No.15 and REC.15 are the same circular
        (
            "DOR.AML.REC.No.15/14.01.001/2021-22",
            "DOR.AML.REC.15/14.01.001/2021-22",
            "rbi-circ-dor-aml-rec-15-2021-22",
        ),
        (
            "DBR.AML.BC.No.27/14.01.001/2019-20",
            "DBR.AML.BC.27/14.01.001/2019-20",
            "rbi-circ-dbr-aml-bc-27-2019-20",
        ),
        # the page left the serial blank (B footnote 6)
        (
            "DBR. AML. BC. No. /14.01.001/2017-18",
            "DBR.AML.BC.No./14.01.001/2017-18",
            "rbi-circ-dbr-aml-bc-no-serial-2017-18",
        ),
    ],
)
def test_reference_spellings_normalise_to_one_key(raw: str, canonical: str, key: str) -> None:
    assert normalise_rbi_reference(f"Amended vide {raw} dated May 4, 2023") == (canonical, key)


def test_amended_vide_circular_with_link() -> None:
    ch = read_footnote(
        note(
            "Amended vide circular DOR.AML.REC.111/14.01.001/2023-24 dated October 17, 2023",
            ids=(12497,),
        )
    )
    assert ch.skip_reason is None
    assert (ch.change_kind, ch.relation_type) == ("amended", "AMENDS")
    assert ch.source is not None
    assert ch.source.key == "rbi-circ-dor-aml-rec-111-2023-24"
    assert ch.source.rbi_id == 12497
    assert ch.effective_on == date(2023, 10, 17)
    assert ch.effective_basis == "inferred"


def test_inserted_is_amends_with_kind_inserted() -> None:
    ch = read_footnote(note("Inserted vide DOR.AML.REC.46/14.01.001/2021-22 dated May 10, 2021"))
    assert (ch.change_kind, ch.relation_type) == ("inserted", "AMENDS")


def test_deleted_is_withdraws() -> None:
    ch = read_footnote(note("Deleted vide DOR.AML.REC.46/14.01.001/2021-22 dated May 10, 2021"))
    assert (ch.change_kind, ch.relation_type) == ("deleted", "WITHDRAWS")


def test_footnote_without_the_word_circular() -> None:
    """Footnote 19 skips the word 'circular'; the reference alone is enough."""
    ch = read_footnote(note("Amended vide DOR.AML.REC.15/14.01.001/2021-22 dated April 1, 2021"))
    assert ch.source is not None and ch.source.key == "rbi-circ-dor-aml-rec-15-2021-22"


def test_gazette_notification_is_a_goi_source() -> None:
    ch = read_footnote(
        note("Inserted vide Gazette Notification G.S.R. 538(E) dated June 1, 2017", "83")
    )
    assert ch.source is not None
    assert (ch.source.key, ch.source.regulator) == ("goi-gsr-538e", "GOI")
    assert ch.source.instrument_type == "gazette_notification"
    assert ch.effective_on == date(2017, 6, 1)


def test_unnamed_amendment_is_keyed_by_its_date() -> None:
    """Footnotes 70-72 and 82: no number, no link. The quoted old wording has its own date."""
    ch = read_footnote(
        note(
            "Deleted vide amendment dated April 20, 2018. Prior to deletion it read as:\n"
            "Banks shall ... as per circular dated May 1, 2015",
            "70",
        )
    )
    assert ch.source is not None and ch.source.key == "rbi-amendment-2018-04-20"
    assert ch.effective_on == date(2018, 4, 20)


def test_only_the_first_line_names_the_source() -> None:
    """Old wording quoted below may cite another circular; it must not be picked up."""
    ch = read_footnote(
        note(
            "Amended vide amendment dated April 20, 2018. Before amendment it read as:\n"
            "In terms of DBR.AML.BC.No.27/14.01.001/2016-17 dated September 1, 2016 ..."
        )
    )
    assert ch.source is not None and ch.source.key == "rbi-amendment-2018-04-20"


def test_unreadable_date_is_uncertain_not_guessed() -> None:
    """B footnote 18 has 'November, 201'."""
    ch = read_footnote(note("Amended vide DBR.AML.BC.No.5/14.01.001/2017-18 dated November, 201"))
    assert ch.skip_reason is None
    assert ch.effective_on is None
    assert ch.effective_basis == "uncertain"
    assert any("could not be read" in w for w in ch.warnings)


def test_link_only_footnote_falls_back_to_the_link_id() -> None:
    ch = read_footnote(note("Amended vide circular dated October 17, 2023", ids=(12497,)))
    assert ch.source is not None and ch.source.key == "rbi-notification-12497"


def test_nothing_to_go_on_is_skipped_with_a_reason() -> None:
    ch = read_footnote(note("Amended vide circular dated October 17, 2023"))
    assert ch.source is None
    assert ch.skip_reason is not None and "no link" in ch.skip_reason


def test_other_footnotes_are_skipped() -> None:
    ch = read_footnote(note("Please refer to Annex I for the format."))
    assert ch.skip_reason is not None and ch.change_kind is None


def test_consolidated_and_shifted_raise_a_warning() -> None:
    """Footnote 135: three paragraphs merged; footnote 82: text moved elsewhere."""
    ch = read_footnote(
        note(
            "Amended vide DOR.AML.REC.111/14.01.001/2023-24 dated October 17, 2023. "
            "Paragraphs 51, 52 and 53 consolidated into paragraph 51."
        )
    )
    assert any("consolidated" in w for w in ch.warnings)


def test_several_link_ids_are_reported() -> None:
    ch = read_footnote(
        note("Amended vide DOR.AML.REC.111/14.01.001/2023-24 dated October 17, 2023", ids=(1, 2))
    )
    assert ch.source is not None and ch.source.rbi_id is None
    assert any("several" in w for w in ch.warnings)


def test_with_effect_from_gives_an_explicit_date() -> None:
    """The 2025 NBFC Direction's footnote 1, verbatim."""
    ch = read_footnote(
        note(
            "Inserted with effect from December 29, 2025 vide Reserve Bank of India "
            "(Non-Banking Financial Companies – Know Your Customer) Amendment Directions, "  # noqa: RUF001 (verbatim from the page)
            "2025 dated December 29, 2025",
            ids=(13236,),
        )
    )
    assert ch.skip_reason is None
    assert ch.change_kind == "inserted"
    assert ch.source is not None and ch.source.key == "rbi-notification-13236"
    assert (ch.effective_on, ch.effective_basis) == (date(2025, 12, 29), "explicit")
    assert ch.issued_on == date(2025, 12, 29)
