"""Phase 3.3: numbers written one way, and the checks on each claim."""

from datetime import date

import pytest

from circulartrail.answering.checks import problem
from circulartrail.answering.numbers import normalise, numbers
from circulartrail.answering.prompts import Claim
from circulartrail.retrieval.search import Hit

DAY = date(2024, 1, 1)
CONTEXT = (
    "Accounts opened using OTP: The aggregate amount of term loans sanctioned shall not exceed "
    "₹60,000 in a year. Records are kept for five years."
)
SOURCES = [
    Hit("1", 1.0, "md", "25(5)", "own words", CONTEXT, date(2016, 2, 25), None),
    Hit("2", 0.9, "md", "Old", "own words", CONTEXT, date(2016, 2, 25), date(2020, 1, 1)),
]
QUOTE = "term loans sanctioned shall not exceed ₹60,000 in a year"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Keep for five years", "keep for 5 years"),
        ("Rupees One Lakh", "rupees 100000"),
        ("rupees fifty thousand", "rupees 50000"),
        ("₹2,50,000", "₹250000"),
        ("1.5 crore", "15000000"),
        ("twenty-four months", "24 months"),
        ("25 per cent", "25%"),
        ("10 percent", "10%"),
        ("one year", "1 year"),
        ("one of those documents", "one of those documents"),  # a pronoun, not a number
    ],
)
def test_normalise(text: str, expected: str) -> None:
    assert normalise(text) == expected


def test_numbers_are_compared_by_value() -> None:
    assert numbers("two lakh rupees for five years") == numbers("5 years, Rs 2,00,000")


def why(text: str, source: str = "S1", quote: str = QUOTE, question: str = "") -> str | None:
    return problem(Claim(text=text, source=source, quote=quote), SOURCES, question, DAY)


def test_a_good_claim_passes() -> None:
    assert why("Term loans may not exceed 60,000 rupees in a year.") is None


def test_spacing_quotation_marks_and_dashes_in_a_quote_do_not_matter() -> None:
    quote = "“term loans  sanctioned – shall not exceed"  # noqa: RUF001
    assert why("The cap is ₹60,000.", quote=quote) is None


@pytest.mark.parametrize("source", ["S3", "S0", "25(5)", ""])
def test_unknown_source(source: str) -> None:
    assert "not one of the sources" in (why("x", source) or "")


def test_clause_not_in_force() -> None:
    assert "not in force" in (why("x", "S2") or "")


def test_invented_or_altered_quote() -> None:
    assert "quote is not in" in (why("x", quote="loans shall not exceed ₹90,000 in a year") or "")


def test_quote_that_proves_nothing() -> None:
    assert "too short" in (why("x", quote="a year") or "")


def test_a_changed_number_is_caught() -> None:
    assert "number 90000" in (why("The cap is ₹90,000 a year.") or "")
    assert "number 10%" in (why("The cap is 10 per cent.") or "")


def test_a_number_from_the_question_needs_one_from_the_source() -> None:
    question = "Is a loan of ₹70,000 allowed?"
    assert why("₹70,000 is above the cap of ₹60,000.", question=question) is None
    assert "number 70000" in (why("A loan of ₹70,000 is allowed.", question=question) or "")
