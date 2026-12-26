"""Phase 4.3-4.4: trails and comparisons, on made-up trails without a database."""

from dataclasses import replace
from datetime import date

import pytest

from circulartrail.graph import compare as c
from circulartrail.graph import trail as t
from circulartrail.storage.queries import ClauseChange, ClauseVersion, Counterpart

D2020, D2024, D2026 = date(2020, 1, 1), date(2024, 1, 1), date(2026, 1, 1)
CHANGED_ON, REPLACED_ON = date(2023, 4, 28), date(2025, 11, 28)
CHANGE = ClauseChange("3", CHANGED_ON, "amended", "circ-111", "REC.111", "inferred", "Footnote 7")


def version(key: str, path: str, text: str, start: date, end: date | None) -> ClauseVersion:
    return ClauseVersion(key, path, None, text, start, end)


OLD = version("old", "3", "more than 25 per cent of the shares", date(2016, 2, 25), CHANGED_ON)
NEW = version("old", "3", "more than 10 percent of the shares", CHANGED_ON, None)
MOVED = version("new", "5", "more than 10 percent of the shares", REPLACED_ON, None)


class FakeReader(t.TrailReader):
    """Clause 3 of `old`, which became clause 5 of `new`. matched=False hides that link."""

    def __init__(self, matched: bool = True) -> None:
        self.matched = matched

    def trail(self, key: str, path: str, as_of: date) -> t.ClauseTrail:
        older = (Counterpart("old", "3", 0.9),) if self.matched and key == "new" else ()
        newer = (Counterpart("new", "5", 0.9),) if self.matched and key == "old" else ()
        found = next(
            (
                v
                for v in (OLD, NEW, MOVED)
                if v.instrument_key == key
                and v.valid_from <= as_of
                and (v.valid_to is None or as_of < v.valid_to)
            ),
            None,
        )
        replaced = key == "old" and as_of >= REPLACED_ON
        status: t.Status = "replaced" if replaced else "in_force" if found else "not_yet"
        return t.ClauseTrail(
            key, path, as_of, status, None if replaced else found,
            (CHANGE,) if key == "old" or older else (), older, newer,
            "new" if key == "old" else None, REPLACED_ON if key == "old" else None,
            has_predecessor=key == "new",
        )  # fmt: skip


def test_changed_words_and_the_circular_behind_them() -> None:
    result = c.compare(FakeReader(), "old", "3", D2020, D2024)
    assert result.outcome == "changed"
    assert c.mark(result.edits) == "more than [-25 per cent-] [+10 percent+] of the shares"
    assert result.because == (CHANGE,)


@pytest.mark.parametrize(("key", "path"), [("old", "3"), ("new", "5")])
def test_a_clause_is_followed_into_the_new_direction(key: str, path: str) -> None:
    result = c.compare(FakeReader(), key, path, D2020, D2026)
    assert (result.before.instrument_key, result.after.instrument_key) == ("old", "new")
    assert result.outcome == "changed" and "moved into new" in result.note
    assert c.compare(FakeReader(), key, path, D2024, D2026).outcome == "same"


def test_without_a_match_the_last_old_wording_is_compared() -> None:
    result = c.compare(FakeReader(matched=False), "old", "3", D2020, D2026)
    assert result.outcome == "changed"
    assert result.after.as_of == date(2025, 11, 27)
    assert "no matching clause was found" in result.note


def test_a_clause_without_a_match_is_not_called_new() -> None:
    """Saying "added" would claim that no such rule existed before."""
    result = c.compare(FakeReader(matched=False), "new", "5", D2020, D2026)
    assert result.outcome == "unknown" and "no matching clause" in result.note


class FirstWordingLost(FakeReader):
    """RBI's page shows only the text after the change."""

    def trail(self, key: str, path: str, as_of: date) -> t.ClauseTrail:
        trail = super().trail(key, path, as_of)
        lost = as_of < CHANGED_ON
        return replace(trail, status="unknown", version=None) if lost else trail


def test_a_lost_wording_is_explained_and_never_guessed() -> None:
    result = c.compare(FirstWordingLost(), "old", "3", D2020, D2024)
    assert (result.outcome, result.edits) == ("unknown", ())
    assert "the wording on 2020-01-01 is not in our documents" in result.note
    assert result.because == (CHANGE,)


def test_dates_in_the_wrong_order() -> None:
    with pytest.raises(ValueError, match="earlier"):
        c.compare(FakeReader(), "old", "3", D2024, D2020)


def test_spaces_around_a_slash_are_not_a_change() -> None:
    edits = c.diff_words("updation/ periodic updation", "updation / periodic updation")
    assert [e.kind for e in edits] == ["same"]


def test_long_unchanged_parts_are_shortened() -> None:
    old = " ".join(f"w{i}" for i in range(50))
    text = c.mark(c.diff_words(old + " five", old + " ten"), keep=2)
    assert text == "... w48 w49 [-five-] [+ten+]"


def test_last_and_later_changes() -> None:
    trail = FakeReader().trail("old", "3", D2020)
    assert (trail.last_change, trail.later_changes) == (None, [CHANGE])
    trail = FakeReader().trail("old", "3", D2024)
    assert (trail.last_change, trail.later_changes) == (CHANGE, [])
