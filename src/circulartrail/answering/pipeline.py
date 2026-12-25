"""The question-answering pipeline as a LangGraph graph (Phase 3.4).

    understand --> retrieve --> write --> check --> finish
        |             ^                     |
        |             +---- broaden <-------+   no claim survived, first attempt
        +--> finish (which date do you mean?)

Each node reads the shared state and returns only the fields it changes.
"""

import operator
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from circulartrail.answering.checks import find_source, problem
from circulartrail.answering.dates import read_date
from circulartrail.answering.prompts import (
    ANSWER_SYSTEM,
    EXPAND_SYSTEM,
    Claim,
    Draft,
    Expansion,
    answer_prompt,
    expand_prompt,
)
from circulartrail.llm.client import LLM, BadReplyError, Reply
from circulartrail.retrieval.search import Hit, Retriever

SOURCES = 16  # with 8, lists such as "documents of a trust" came back incomplete
SOURCES_RETRY = 32
MAX_ATTEMPTS = 2

Status = Literal["answered", "partial", "refused", "need_date"]


@dataclass(frozen=True)
class Options:
    """Parts that an evaluation can switch off, to measure what they add."""

    date_filter: bool = True  # off = an ordinary RAG system that ignores dates
    expand: bool = True


@dataclass(frozen=True)
class Step:
    """What one step cost. Written for every step of every question."""

    name: str
    seconds: float
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    cached: bool = False


@dataclass(frozen=True)
class CitedClaim:
    text: str
    quote: str
    instrument_key: str
    path: str
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True)
class Answer:
    question: str
    status: Status
    as_of: date | None
    date_note: str
    claims: list[CitedClaim] = field(default_factory=list)
    note: str = ""  # what is missing, or why there is no answer
    dropped: list[str] = field(default_factory=list)  # claims removed by the checks, with reason
    sources: list[Hit] = field(default_factory=list)  # what the model was shown last
    steps: list[Step] = field(default_factory=list)


class State(TypedDict, total=False):
    question: str
    today: date
    as_of: date | None
    date_note: str
    terms: list[str]
    attempt: int
    sources: list[Hit]
    draft: Draft
    claims: list[CitedClaim]
    dropped: list[str]  # over all attempts
    incomplete: bool  # the last attempt lost a claim
    failure: str
    steps: Annotated[list[Step], operator.add]  # each node's steps are added, not replaced


class Pipeline:
    def __init__(self, llm: LLM, retriever: Retriever, options: Options | None = None) -> None:
        self._llm = llm
        self._retriever = retriever
        self._options = options or Options()
        self._graph = self._build()

    def ask(self, question: str, today: date, as_of: date | None = None) -> Answer:
        """as_of=None reads the date from the question. LLMError means the model is unusable."""
        start: State = {"question": question, "today": today, "as_of": as_of, "attempt": 1}
        return _to_answer(self._graph.invoke(start))

    def _build(self) -> Any:
        g = StateGraph(State)
        for name, node in {
            "understand": self._understand,
            "retrieve": self._retrieve,
            "write": self._write,
            "check": self._check,
            "broaden": self._broaden,
        }.items():
            g.add_node(name, node)  # type: ignore[call-overload]
        g.add_edge(START, "understand")
        g.add_conditional_edges("understand", _after_understand, ["retrieve", END])
        g.add_conditional_edges("retrieve", _after_retrieve, ["write", END])
        g.add_edge("write", "check")
        g.add_conditional_edges("check", _after_check, ["broaden", END])
        g.add_edge("broaden", "retrieve")
        return g.compile()

    # ---- nodes ----

    def _understand(self, s: State) -> State:
        out: State = {"terms": [], "dropped": []}
        as_of = s.get("as_of")
        time_words_matter = False
        if as_of is not None:
            out["date_note"] = f"date given: {as_of}"
        else:
            reading = read_date(s["question"], s["today"])
            as_of = reading.as_of
            out["date_note"] = reading.note
            time_words_matter = not reading.found
        out["as_of"] = as_of
        if as_of is None or not self._options.expand:
            return out

        reply, step = self._expand(s["question"], [])
        out["steps"] = [step]
        if reply:
            out["terms"] = reply.value.terms
            # The rules found no date, but the model saw words about time ("when Aadhaar was
            # still mandatory"). Today would be a guess, so ask.
            words = reply.value.time_words.strip()
            if time_words_matter and words and words.lower() in s["question"].lower():
                out["as_of"] = None
                out["date_note"] = f'"{words}" does not name one day'
        return out

    def _retrieve(self, s: State) -> State:
        begin = time.perf_counter()
        # The question stays in the search text, so poor terms can add noise but lose nothing.
        query = " ".join([s["question"], *s["terms"]])
        day = s["as_of"] if self._options.date_filter else None
        limit = SOURCES if s["attempt"] == 1 else SOURCES_RETRY
        hits = self._retriever.search(query, day, "hybrid", limit)
        out: State = {"sources": hits, "steps": [Step("retrieve", time.perf_counter() - begin)]}
        if not hits:
            out["failure"] = f"no rule in the collection was in force on {s['as_of']}"
        return out

    def _write(self, s: State) -> State:
        prompt = answer_prompt(s["question"], str(s["as_of"]), s["sources"])
        try:
            reply = self._llm.ask(ANSWER_SYSTEM, prompt, Draft)
        except BadReplyError as e:
            return {"draft": Draft(claims=[], missing=""), "failure": f"unusable reply: {e}"}
        return {"draft": reply.value, "failure": "", "steps": [_llm_step("write", reply)]}

    def _check(self, s: State) -> State:
        day = s["as_of"] if self._options.date_filter else None
        kept: list[CitedClaim] = []
        dropped = list(s["dropped"])
        for claim in s["draft"].claims:
            why = problem(claim, s["sources"], s["question"], day)
            if why:
                dropped.append(f"{claim.text} ({why})")
            else:
                kept.append(_cite(claim, s["sources"]))
        lost = len(s["draft"].claims) > len(kept)
        return {"claims": kept, "dropped": dropped, "incomplete": lost}

    def _broaden(self, s: State) -> State:
        out: State = {"attempt": s["attempt"] + 1}
        if self._options.expand:
            reply, step = self._expand(s["question"], s["terms"])
            out["steps"] = [step]
            if reply:
                out["terms"] = [*s["terms"], *reply.value.terms]
        return out

    def _expand(self, question: str, tried: list[str]) -> tuple[Reply[Expansion] | None, Step]:
        try:
            reply = self._llm.ask(EXPAND_SYSTEM, expand_prompt(question, tried), Expansion)
        except BadReplyError:
            return None, Step("expand", 0.0)  # searching with the question alone still works
        return reply, _llm_step("expand", reply)


# ---- edges: pure functions of the state ----


def _after_understand(s: State) -> str:
    return END if s["as_of"] is None else "retrieve"


def _after_retrieve(s: State) -> str:
    return "write" if s["sources"] else END


def _after_check(s: State) -> str:
    return "broaden" if not s["claims"] and s["attempt"] < MAX_ATTEMPTS else END


# ---- helpers ----


def _llm_step(name: str, reply: Reply[Any]) -> Step:
    u = reply.usage
    return Step(name, reply.seconds, u.input_tokens, u.output_tokens, reply.cost_usd, reply.cached)


def _cite(claim: Claim, sources: list[Hit]) -> CitedClaim:
    h = find_source(claim, sources)
    assert h is not None  # the checks passed
    return CitedClaim(claim.text, claim.quote, h.instrument_key, h.path, h.valid_from, h.valid_to)


def _to_answer(s: State) -> Answer:
    claims = s.get("claims", [])
    dropped = s.get("dropped", [])
    missing = s["draft"].missing.strip() if "draft" in s else ""
    status: Status
    if s["as_of"] is None:
        status, note = "need_date", "Please name one date, for example 2024-03-31."
    elif not claims:
        status = "refused"
        note = s.get("failure") or missing or "The rules found do not answer this question."
    elif missing or s["incomplete"]:
        status = "partial"
        note = missing or "Part of the answer was removed because it could not be verified."
    else:
        status, note = "answered", ""
    return Answer(
        question=s["question"],
        status=status,
        as_of=s["as_of"],
        date_note=s["date_note"],
        claims=claims,
        note=note,
        dropped=dropped,
        sources=s.get("sources", []),
        steps=s.get("steps", []),
    )
