"""A second opinion on the claims that passed the checks of Phase 3 (Phase 6.4).

It returns doubts, not decisions: real answers hold few wrong claims, so most claims that a
checker doubts are right, and removing them would do more harm than good (ADR-024).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from circulartrail.llm.client import LLM, BadReplyError, Reply
from circulartrail.verify import judge
from circulartrail.verify.entailment import Entailment

# "More likely than not." A lower limit finds a few more wrong claims, but flags seven times as
# many right ones (E009), and people stop reading warnings that are mostly wrong.
LIMIT = 0.5
UNSURE = "the clause may say something else"


@dataclass(frozen=True)
class Item:
    clause: str  # its own words
    context: str  # its parents' words + its own words
    claim: str


@dataclass(frozen=True)
class Opinion:
    doubts: list[str]  # one per claim: why it may be wrong, or "" for no doubt
    replies: list[Reply[judge.Verdicts]] = field(default_factory=list)  # for the cost report


class Verifier(Protocol):
    def check(self, items: Sequence[Item]) -> Opinion: ...


class LocalVerifier:
    """A small entailment model: free, but it only says that something is off, not what.

    It asks "does the clause rule this out?" and not "does the clause prove this?". The second
    question doubts nearly every right claim about a list item, whose sentence starts in the
    parent clause (E009).
    """

    def __init__(self, model: Entailment, limit: float = LIMIT) -> None:
        self._model = model
        self._limit = limit

    def check(self, items: Sequence[Item]) -> Opinion:
        chances = [self._model.infer(i.clause, [i.claim])[0].rules_out for i in items]
        return Opinion([UNSURE if c > self._limit else "" for c in chances])


class JudgeVerifier:
    """The language model reads clause and claim again, without the question.

    With `first`, it is asked only about the claims that the cheaper checker doubts.
    """

    def __init__(self, llm: LLM, first: Verifier | None = None) -> None:
        self._llm = llm
        self._first = first

    def check(self, items: Sequence[Item]) -> Opinion:
        ask = list(range(len(items)))
        if self._first:
            ask = [i for i, doubt in enumerate(self._first.check(items).doubts) if doubt]
        doubts = [""] * len(items)
        replies = []
        for start in range(0, len(ask), judge.PER_CALL):
            part = ask[start : start + judge.PER_CALL]
            try:
                verdicts, reply = judge.judge(
                    self._llm, [(items[i].context, items[i].claim) for i in part]
                )
            except BadReplyError:
                verdicts = [None] * len(part)
            else:
                replies.append(reply)
            for i, v in zip(part, verdicts, strict=True):
                if v is None:
                    doubts[i] = "it could not be checked"
                elif v.verdict == "unsupported":
                    doubts[i] = v.reason.strip() or "the clause does not say this"
        return Opinion(doubts, replies)
