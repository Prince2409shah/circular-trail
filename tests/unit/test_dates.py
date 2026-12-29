"""Phase 3.2: the date is read from the question by fixed rules."""

from datetime import date

import pytest

from circulartrail.answering.dates import read_date, read_two_dates

TODAY = date(2026, 12, 25)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What was the limit on 2023-04-28?", date(2023, 4, 28)),
        ("What was the limit on 05/04/2023?", date(2023, 4, 5)),  # India writes the day first
        ("Rule on 5th April 2023?", date(2023, 4, 5)),
        ("Rule on April 5, 2023?", date(2023, 4, 5)),
        ("What applied in February 2024?", date(2024, 2, 29)),
        ("What applied in 2021?", date(2021, 12, 31)),
        ("What applied in early 2021?", date(2021, 3, 31)),
        ("What applied in mid-2021?", date(2021, 6, 30)),
        ("What applied before April 2023?", date(2023, 3, 31)),
        ("What applied before 2023?", date(2022, 12, 31)),
        ("What applied last year?", date(2025, 12, 31)),
        ("What applies now?", TODAY),
    ],
)
def test_reads_the_date(question: str, expected: date) -> None:
    reading = read_date(question, TODAY)
    assert (reading.as_of, reading.found) == (expected, True)


def test_a_period_that_is_still_running_ends_today() -> None:
    assert read_date("What applies in 2026?", TODAY).as_of == TODAY
    assert read_date("What applies in December 2026?", TODAY).as_of == TODAY


def test_a_named_future_date_is_kept() -> None:
    assert read_date("What applies on 1 March 2027?", TODAY).as_of == date(2027, 3, 1)


@pytest.mark.parametrize(
    "question",
    [
        "How often is KYC refreshed?",
        "What does the 2016 Direction say about trusts?",
        "Is a relative as defined in the Companies Act, 2013 accepted?",
        "Must we follow the Order dated 2 February 2021?",
    ],
)
def test_years_in_names_are_not_dates(question: str) -> None:
    reading = read_date(question, TODAY)
    assert (reading.as_of, reading.found) == (TODAY, False)


@pytest.mark.parametrize(
    "question",
    [
        "What changed after 2023?",
        "What applied since April 2020?",
        "What applied between 2020 and 2023?",
        "Compare the rules in 2020 and in 2024",
        "What applied on 31/02/2024?",
    ],
)
def test_unclear_dates_are_not_guessed(question: str) -> None:
    assert read_date(question, TODAY).as_of is None


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("What changed between 2020 and 2024?", date(2020, 12, 31), date(2024, 12, 31)),
        ("KYC refresh in 2020 vs 2024", date(2020, 12, 31), date(2024, 12, 31)),
        ("from March 2021 to June 2023", date(2021, 3, 31), date(2023, 6, 30)),
        ("What changed since May 2021?", date(2021, 4, 30), TODAY),
        ("What was added after 2023?", date(2023, 12, 31), TODAY),
        ("the rules before and after May 2021", date(2021, 4, 30), date(2021, 5, 31)),
        ("Is it different now from 1 January 2019?", date(2019, 1, 1), TODAY),
        ("on 1 June 2024 and on 1 June 2023", date(2023, 6, 1), date(2024, 6, 1)),
    ],
)
def test_two_dates(question: str, start: date, end: date) -> None:
    assert read_two_dates(question, TODAY) == (start, end)


@pytest.mark.parametrize(
    "question",
    [
        "What changed?",
        "How did it look in 2020?",
        "Compare 1 May 2020, 1 May 2021 and 1 May 2022",
        "between 31/02/2023 and 2024",
        "How is the 2025 Direction different from the 2016 Direction?",
    ],
)
def test_unclear_comparisons(question: str) -> None:
    assert read_two_dates(question, TODAY) is None
