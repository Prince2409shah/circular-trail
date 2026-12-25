"""Write numbers one way, so that "five years" and "5 years" can be compared (Phase 3.3)."""

import re

_SMALL_WORDS = [
    *("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"),
    *("ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen"),
    *("eighteen", "nineteen"),
]
_TEN_WORDS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SMALL = {word: i for i, word in enumerate(_SMALL_WORDS)}
_TENS = {word: 10 * i for i, word in enumerate(_TEN_WORDS, start=2)}
_BIG = {"hundred": 100, "thousand": 1_000, "lakh": 100_000, "crore": 10_000_000}
_WORDS = _SMALL | _TENS
_UNITS = r"(?:years?|months?|weeks?|(?:working |business )?days?|hours?|minutes?|times?)"
_ANY_WORD = "|".join(_WORDS)
_NUMBER_WORDS = re.compile(
    rf"\b(?:{_ANY_WORD}|\d+(?:\.\d+)?)"
    rf"(?:[\s-]+(?:{_ANY_WORD}|{'|'.join(_BIG)}))*\b"
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?%?")


def normalise(text: str) -> str:
    """Lower case, digits for number words, % for "per cent", no commas inside numbers."""
    t = " ".join(text.lower().replace("\u2019", "'").replace("\u2018", "'").split())
    t = t.replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    t = _NUMBER_WORDS.sub(lambda m: _to_digits(m, t), t)
    return re.sub(r"(?<=\d)\s*(?:per\s?cent|percent|%)", "%", t)


def numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(normalise(text)))


def _to_digits(m: re.Match[str], text: str) -> str:
    words = re.split(r"[\s-]+", m.group())
    # "one" is usually a pronoun ("one of those documents"), so it needs a unit after it.
    if words == ["one"] and not re.match(rf"\s*(?:{_UNITS}|per\s?cent|%)\b", text[m.end() :]):
        return "one"
    total, part = 0.0, 0.0
    for w in words:
        if w in _BIG:
            part = (part or 1) * _BIG[w]
            if _BIG[w] > 100:
                total, part = total + part, 0.0
        else:
            part += _WORDS[w] if w in _WORDS else float(w)
    value = total + part
    return str(int(value)) if value == int(value) else str(value)
