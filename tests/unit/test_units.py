"""Phase 2.2: dated search units. No database needed."""

from datetime import date, timedelta

from circulartrail.retrieval.units import build_units
from circulartrail.storage.queries import ClauseVersion

D2016, D2020, D2023, D2025 = (
    date(2016, 2, 25),
    date(2020, 1, 9),
    date(2023, 4, 28),
    date(2025, 11, 28),
)


def cv(
    path: str, text: str, start: date, end: date | None = None, key: str = "md"
) -> ClauseVersion:
    return ClauseVersion(key, path, None, text, start, end)


PARENT_OLD = cv("31", "Partnership: certified copies of:", D2016, D2020)
PARENT_NEW = cv("31", "Partnership: certified copies or e-documents of:", D2020)
CHILD = cv("31(a)", "Registration certificate", D2016)


def test_child_is_split_when_its_parent_changes() -> None:
    units = [u for u in build_units([PARENT_OLD, PARENT_NEW, CHILD]) if u.path == "31(a)"]
    assert [(u.valid_from, u.valid_to) for u in units] == [(D2016, D2020), (D2020, None)]
    assert units[0].search_text == f"{PARENT_OLD.text}\nRegistration certificate"
    assert units[1].search_text == f"{PARENT_NEW.text}\nRegistration certificate"
    assert {u.text for u in units} == {"Registration certificate"}  # what we cite is unchanged


def test_without_context_nothing_is_split() -> None:
    units = build_units([PARENT_OLD, PARENT_NEW, CHILD], with_context=False)
    child = [u for u in units if u.path == "31(a)"]
    assert [(u.search_text, u.valid_from, u.valid_to) for u in child] == [
        ("Registration certificate", D2016, None)
    ]


def test_parent_rows_with_the_same_words_do_not_split_the_child() -> None:
    same = [cv("31", "Same words", D2016, D2020), cv("31", "Same words", D2020), CHILD]
    child = [u for u in build_units(same) if u.path == "31(a)"]
    assert [(u.valid_from, u.valid_to) for u in child] == [(D2016, None)]


def test_parent_with_unknown_wording_is_left_out_for_that_period() -> None:
    child = [u for u in build_units([PARENT_NEW, CHILD]) if u.path == "31(a)"]
    assert [u.search_text for u in child] == [
        "Registration certificate",
        f"{PARENT_NEW.text}\nRegistration certificate",
    ]


def test_repealed_instrument_stops_on_the_repeal_date() -> None:
    late = cv("40", "Inserted after the repeal", D2025)
    units = build_units([PARENT_NEW, late], repealed_on={"md": D2025})
    assert [(u.path, u.valid_to) for u in units] == [("31", D2025)]
    assert units[0].in_force_on(D2025 - timedelta(days=1)) and not units[0].in_force_on(D2025)


def test_same_path_in_another_instrument_is_not_a_parent() -> None:
    other = cv("31", "Other instrument", D2016, key="nbfc")
    child = [u for u in build_units([other, CHILD]) if u.path == "31(a)"]
    assert [u.search_text for u in child] == ["Registration certificate"]


def test_empty_clause_gives_no_unit_and_ids_are_stable() -> None:
    versions = [cv("4", " ", D2016), PARENT_OLD, PARENT_NEW, CHILD]
    first, second = build_units(versions), build_units(versions)
    assert "4" not in {u.path for u in first}
    assert [u.id for u in first] == [u.id for u in second]
    assert len({u.id for u in first}) == len(first)


def test_never_two_units_of_one_clause_on_one_day() -> None:
    units = build_units([PARENT_OLD, PARENT_NEW, CHILD, cv("31", "x", D2023, key="nbfc")])
    for day in (D2016, D2020 - timedelta(days=1), D2020, D2023):
        live = [(u.instrument_key, u.path) for u in units if u.in_force_on(day)]
        assert len(live) == len(set(live))


def test_links_belong_to_one_wording() -> None:
    first = PARENT_OLD.valid_from
    links = {("md", "31", first): ("16",)}
    old, new = [
        u for u in build_units([PARENT_OLD, PARENT_NEW], references=links) if u.path == "31"
    ]
    assert (old.links, new.links) == (("16",), ())
