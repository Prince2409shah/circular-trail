"""Check each claim of the model against its source, without a model (Phase 3.3).

These checks catch an invented source, an invented or altered quote, a clause that was not in
force, and a changed number. They cannot tell whether a correct quote really supports the
claim: that is the job of the second reader in `circulartrail.verify`.
"""

import re
from collections.abc import Sequence
from datetime import date

from circulartrail.answering.numbers import normalise, numbers
from circulartrail.answering.prompts import Claim
from circulartrail.retrieval.search import Hit

MIN_QUOTE_WORDS = 3  # "the NBFC" can be found in any clause and proves nothing


def find_source(claim: Claim, sources: Sequence[Hit]) -> Hit | None:
    m = re.fullmatch(r"S(\d+)", claim.source.strip())
    i = int(m.group(1)) if m else 0
    return sources[i - 1] if 1 <= i <= len(sources) else None


def problem(claim: Claim, sources: Sequence[Hit], question: str, as_of: date | None) -> str | None:
    """Why the claim must be dropped, or None if it passed. as_of=None skips the date check."""
    source = find_source(claim, sources)
    if source is None:
        return f"cites {claim.source!r}, which is not one of the sources"
    if as_of is not None and not source.in_force_on(as_of):
        return f"cites {source.path}, which was not in force on {as_of}"

    quote = _plain(claim.quote)
    if len(quote.split()) < MIN_QUOTE_WORDS and quote != _plain(source.text):
        return "the quote is too short to prove anything"
    if quote not in _plain(source.context):
        return f"the quote is not in {source.path}"

    known = numbers(source.context)
    unknown = numbers(claim.text) - known
    # A claim may repeat a number of the question ("₹70,000 is above the limit of ₹60,000"),
    # but then it must also give one from the source.
    if unknown and not (unknown <= numbers(question) and numbers(claim.text) & known):
        return f"the number {', '.join(sorted(unknown))} is not in {source.path}"
    return None


def _plain(text: str) -> str:
    """Only letters and digits, so that spacing, quotation marks and dashes don't matter."""
    return " ".join(re.findall(r"[^\W_]+|%", normalise(text)))
