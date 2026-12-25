"""Find the date a question asks about, with fixed rules (Phase 3.2).

A wrong date gives the wrong law, so this is not left to a language model. When the wording is
unclear ("after 2023", or two dates), we ask the user instead of guessing.
"""

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?P<year>(?:19|20)\d\d)"

_BARE_YEAR = rf"\b{_YEAR}\b"

# Tried from most to least exact. A bare year counts only after a word such as "in", because
# "the 2016 Direction" and "the Companies Act, 2013" are names, not dates.
_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        rf"\b{_YEAR}-(?P<month>\d\d)-(?P<day>\d\d)\b",
        rf"\b(?P<day>\d{{1,2}})[/.](?P<month>\d{{1,2}})[/.]{_YEAR}\b",  # Indian order: day first
        rf"\b{_DAY}\s+(?:of\s+)?{_MONTH},?\s+{_YEAR}\b",
        rf"\b{_MONTH}\s+{_DAY},?\s+{_YEAR}\b",
        rf"\b{_MONTH},?\s+{_YEAR}\b",
        rf"\b(?P<part>early|mid|late)[\s-]+{_YEAR}\b",
        _BARE_YEAR,
    )
]
_YEAR_FOLLOWS = re.compile(
    r"\b(?:in|during|by|as of|as on|before|prior to|after|since|from|until|till|between)\s+$",
    re.IGNORECASE,
)
_TODAY = re.compile(r"\b(?:today|now|currently|at present|right now)\b", re.IGNORECASE)
_LAST_YEAR = re.compile(r"\blast year\b", re.IGNORECASE)
_BEFORE = re.compile(r"\b(?:before|prior to)\s+$", re.IGNORECASE)
_OPEN = re.compile(r"\b(?:after|since|from|until|till|between)\s+$", re.IGNORECASE)
_NAME = re.compile(r"\bdated\s+$", re.IGNORECASE)  # "the Order dated 2 February 2021"
_PART_END = {"early": (3, 31), "mid": (6, 30), "late": (12, 31)}


@dataclass(frozen=True)
class DateReading:
    as_of: date | None  # None = unclear, ask the user
    note: str  # how the date was chosen, shown with the answer
    found: bool = True  # False = the question has no date that we recognise


def read_date(question: str, today: date) -> DateReading:
    days: list[date] = []
    rest = question
    for pattern in _PATTERNS:
        for m in pattern.finditer(rest):
            before = rest[: m.start()]
            if _NAME.search(before):
                continue
            if pattern.pattern == _BARE_YEAR and not _YEAR_FOLLOWS.search(before):
                continue
            if _OPEN.search(before):
                return DateReading(None, f'"{_words(before, m)}" does not name one day')
            period = _period(m)
            if period is None:
                return DateReading(None, f'"{m.group()}" is not a real date')
            start, end = period
            # Within a period the law can change. We take its last day, but never a future one.
            day = start - timedelta(days=1) if _BEFORE.search(before) else end
            days.append(today if start <= today < day else day)
        # Blank out what was read, so that "15 March 2024" is not read again as "March 2024".
        rest = pattern.sub(lambda m: " " * len(m.group()), rest)

    if _LAST_YEAR.search(rest):
        days.append(date(today.year - 1, 12, 31))
    if _TODAY.search(rest):
        days.append(today)

    if len(set(days)) > 1:
        return DateReading(None, "the question names more than one date")
    if not days:
        return DateReading(today, "no date in the question, so today's rules are used", found=False)
    return DateReading(days[0], f"the question was read as asking about {days[0]}")


_SINCE = re.compile(r"\bsince\s+$", re.IGNORECASE)
_FROM_THEN_ON = re.compile(r"(?:\bsince|\bfrom|(?<!before and )\bafter)\s+$", re.IGNORECASE)
_BEFORE_AND_AFTER = re.compile(r"\bbefore and after\s+$", re.IGNORECASE)
_JOINED_YEAR = re.compile(rf"\b(?:and|to|with|vs\.?|versus)\s+(?={_BARE_YEAR})", re.IGNORECASE)


def read_two_dates(question: str, today: date) -> tuple[date, date] | None:
    """The two days a comparison is about, earlier first, or None if they are not clear.

    "between 2020 and 2024"      the last days of both years, as in read_date
    "since May 2021"             30 April 2021 and today, so a change in May 2021 is included
    "before and after May 2021"  30 April and 31 May 2021
    """
    # The bare-year pattern wants a word such as "in" before the year; "and 2024" has none.
    rest = _JOINED_YEAR.sub(lambda m: f"{m.group()}in ", question)
    days: set[date] = set()
    until_today = _TODAY.search(rest) is not None
    for pattern in _PATTERNS:
        for m in pattern.finditer(rest):
            before = rest[: m.start()]
            bare = pattern.pattern == _BARE_YEAR
            if _NAME.search(before) or (bare and not _YEAR_FOLLOWS.search(before)):
                continue
            period = _period(m)
            if period is None:
                return None
            start, end = period
            last = min(end, today) if start <= today else end
            if _BEFORE_AND_AFTER.search(before):
                days |= {start - timedelta(days=1), last}
            elif _SINCE.search(before) or _BEFORE.search(before):
                days.add(start - timedelta(days=1))
            else:
                days.add(last)
            until_today = until_today or _FROM_THEN_ON.search(before) is not None
        rest = pattern.sub(lambda m: " " * len(m.group()), rest)
    if _LAST_YEAR.search(rest):
        days.add(date(today.year - 1, 12, 31))
    if until_today and len(days) == 1:
        days.add(today)
    return (min(days), max(days)) if len(days) == 2 else None


def _period(m: re.Match[str]) -> tuple[date, date] | None:
    """First and last day of what was matched, or None for something like 31/02/2024."""
    g = m.groupdict()
    year = int(g["year"])
    try:
        if part := g.get("part"):
            month, day = _PART_END[part.lower()]
            return date(year, month, day), date(year, month, day)
        if month_text := g.get("month"):
            is_number = month_text.isdigit()
            month = int(month_text) if is_number else _MONTHS.index(month_text[:3].lower()) + 1
            if day_text := g.get("day"):
                exact = date(year, month, int(day_text))
                return exact, exact
            return date(year, month, 1), date(year, month, monthrange(year, month)[1])
        return date(year, 1, 1), date(year, 12, 31)
    except ValueError:
        return None


def _words(before: str, m: re.Match[str]) -> str:
    return f"{before.split()[-1]} {m.group()}"
