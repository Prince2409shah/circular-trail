"""The question-answering pipeline as a LangGraph graph (Phase 3.4, extended in 4.8 and 6.4).

    understand --> retrieve --> write --> check --> verify --> finish
        |             ^                     |
        |             +---- broaden <-------+   no claim survived, first attempt
        +--> compare --> finish   what changed between two days (no language model)
        +--> trace -----> finish   which document changed a rule (no language model)
        +--> finish (which date do you mean?)

Each node reads the shared state and returns only the fields it changes.
"""

import operator
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from circulartrail.answering.checks import find_source, problem
from circulartrail.answering.dates import read_date, read_two_dates
from circulartrail.answering.prompts import (
    ANSWER_SYSTEM,
    EXPAND_SYSTEM,
    Claim,
    Draft,
    Expansion,
    answer_prompt,
    expand_prompt,
)
from circulartrail.classify.intent import IntentClassifier
from circulartrail.graph.compare import Comparison, compare
from circulartrail.graph.trail import ClauseTrail, TrailReader
from circulartrail.llm.client import LLM, BadReplyError, Reply
from circulartrail.retrieval.search import Hit, Retriever
from circulartrail.verify.verifier import Item, Verifier

SOURCES = 16  # with 8, lists such as "documents of a trust" came back incomplete
SOURCES_RETRY = 32
MAX_ATTEMPTS = 2
COMPARED = 3  # clauses taken from the search on each of the two days
TRACED = 3
_OUTCOME_ORDER = {"changed": 0, "added": 0, "removed": 0, "same": 1, "unknown": 2}
SURE_OF_HISTORY = 0.5  # below this, a "history" question is answered like any other

Status = Literal["answered", "partial", "refused", "need_date", "compared", "traced"]


@dataclass(frozen=True)
class Options:
    """Parts that an evaluation can switch off, to measure what they add."""

    date_filter: bool = True  # off = an ordinary RAG system that ignores dates
    expand: bool = True
    follow_links: bool = True
    rerank: bool = True
    verify: bool = True  # only if the pipeline was given a verifier


@dataclass(frozen=True)
class Links:
    """What the pipeline needs to use the links between documents and clauses."""

    reader: TrailReader
    classifier: IntentClassifier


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
    doubt: str = ""  # why a second reader is not convinced; the claim is still shown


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
    comparisons: list[Comparison] = field(default_factory=list)  # status "compared"
    trails: list[ClauseTrail] = field(default_factory=list)  # who changed the clauses shown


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
    between: tuple[date, date]
    route: Literal["answer", "compare", "trace"]
    comparisons: list[Comparison]
    trails: list[ClauseTrail]
    steps: Annotated[list[Step], operator.add]  # each node's steps are added, not replaced


class Pipeline:
    def __init__(
        self,
        llm: LLM,
        retriever: Retriever,
        options: Options | None = None,
        links: Links | None = None,
        verifier: Verifier | None = None,
    ) -> None:
        """links=None answers every question from the text alone, without trails.

        verifier=None leaves out the second opinion on the claims.
        """
        self._llm = llm
        self._retriever = retriever
        self._options = options or Options()
        self._links = links
        self._verifier = verifier if self._options.verify else None
        self._graph = self._build()

    def ask(self, question: str, today: date, as_of: date | None = None) -> Answer:
        """as_of=None reads the date from the question. LLMError means the model is unusable."""
        for step in self.stream(question, today, as_of):
            if isinstance(step, Answer):
                return step
        raise AssertionError("unreachable: the last item is always the answer")

    def stream(
        self, question: str, today: date, as_of: date | None = None
    ) -> Iterator[str | Answer]:
        """Like ask, but yields the name of every finished step first, then the answer."""
        start: State = {"question": question, "today": today, "as_of": as_of, "attempt": 1}
        state: Any = start
        for mode, chunk in self._graph.stream(start, stream_mode=["updates", "values"]):
            if mode == "values":
                state = chunk
            else:
                yield from chunk
        yield self._with_trails(_to_answer(state))

    def _with_trails(self, answer: Answer) -> Answer:
        if self._links is None or answer.as_of is None or not answer.claims:
            return answer
        cited = dict.fromkeys((c.instrument_key, c.path) for c in answer.claims)
        reader, day = self._links.reader, answer.as_of
        return replace(answer, trails=[reader.trail(key, path, day) for key, path in cited])

    def _build(self) -> Any:
        g = StateGraph(State)
        for name, node in {
            "understand": self._understand,
            "retrieve": self._retrieve,
            "write": self._write,
            "check": self._check,
            "broaden": self._broaden,
            "verify": self._verify,
            "compare": self._compare,
            "trace": self._trace,
        }.items():
            g.add_node(name, node)  # type: ignore[call-overload]
        g.add_edge(START, "understand")
        g.add_conditional_edges(
            "understand", _after_understand, ["retrieve", "compare", "trace", END]
        )
        g.add_conditional_edges("retrieve", _after_retrieve, ["write", END])
        g.add_edge("write", "check")
        g.add_conditional_edges("check", _after_check, ["broaden", "verify", END])
        g.add_edge("broaden", "retrieve")
        g.add_edge("verify", END)
        g.add_edge("compare", END)
        g.add_edge("trace", END)
        return g.compile()

    # ---- nodes ----

    def _understand(self, s: State) -> State:
        out: State = {"terms": [], "dropped": [], "route": "answer"}
        as_of = s.get("as_of")
        if self._links and as_of is None:
            other = _other_route(self._links.classifier, s["question"], s["today"])
            if other:
                return {**out, **other}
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
        hits = self._retriever.search(
            query,
            day,
            "hybrid",
            limit,
            follow_links=self._options.follow_links,
            rerank_for=s["question"] if self._options.rerank else None,
        )
        out: State = {"sources": hits, "steps": [Step("retrieve", time.perf_counter() - begin)]}
        if not hits:
            out["failure"] = f"no rule in the collection was in force on {s['as_of']}"
        return out

    def _compare(self, s: State) -> State:
        assert self._links is not None
        begin = time.perf_counter()
        start, end = s["between"]
        found: dict[tuple[str, str], Comparison] = {}
        # Search both days: a deleted clause is only found on the first one.
        for day in (end, start):
            for h in self._retriever.search(s["question"], day, "hybrid", COMPARED):
                c = compare(self._links.reader, h.instrument_key, h.path, start, end)
                found.setdefault((c.after.instrument_key, c.after.path), c)
        # Changed clauses first; the search order decides among equals.
        shown = sorted(found.values(), key=lambda c: _OUTCOME_ORDER[c.outcome])
        return {"comparisons": shown, "steps": [Step("compare", time.perf_counter() - begin)]}

    def _trace(self, s: State) -> State:
        assert self._links is not None and s["as_of"] is not None
        begin = time.perf_counter()
        hits = self._retriever.search(s["question"], s["as_of"], "hybrid", TRACED)
        trails = [self._links.reader.trail(h.instrument_key, h.path, s["as_of"]) for h in hits]
        return {"trails": trails, "steps": [Step("trace", time.perf_counter() - begin)]}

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

    def _verify(self, s: State) -> State:
        """Mark the claims that a second reader doubts. Nothing is removed."""
        if self._verifier is None:
            return {}
        begin = time.perf_counter()
        cited = {(h.instrument_key, h.path, h.valid_from): h for h in s["sources"]}
        items = []
        for c in s["claims"]:
            h = cited[c.instrument_key, c.path, c.valid_from]
            items.append(Item(h.text, h.context, c.text))
        opinion = self._verifier.check(items)
        steps = [_llm_step("verify", r) for r in opinion.replies]
        return {
            "claims": [
                replace(c, doubt=d) for c, d in zip(s["claims"], opinion.doubts, strict=True)
            ],
            "steps": steps or [Step("verify", time.perf_counter() - begin)],
        }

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
    if s["route"] != "answer":
        return s["route"]
    return END if s["as_of"] is None else "retrieve"


def _after_retrieve(s: State) -> str:
    return "write" if s["sources"] else END


def _after_check(s: State) -> str:
    if s["claims"]:
        return "verify"
    return "broaden" if s["attempt"] < MAX_ATTEMPTS else END


# ---- helpers ----


def _other_route(classifier: IntentClassifier, question: str, today: date) -> State | None:
    """The state for a comparison or a trail, or None for an ordinary question.

    Being wrong here hides an answer, so both routes need more than the classifier's word:
    a comparison needs two dates, a trail needs a clear majority.
    """
    kind, chance = classifier.predict(question)
    if kind == "compare" and (days := read_two_dates(question, today)):
        note = f"comparing {days[0]} with {days[1]}"
        return {"route": "compare", "between": days, "as_of": days[1], "date_note": note}
    if kind == "history" and chance >= SURE_OF_HISTORY:
        return {"route": "trace", "as_of": today, "date_note": f"amendments up to {today}"}
    return None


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
    if missing:
        missing = f"Not found in the rules: {missing}"
    status: Status
    if s["route"] != "answer":
        shown = s.get("comparisons") or s.get("trails")
        status = "compared" if s["route"] == "compare" else "traced"
        note = "These clauses match the question best. Check that they are the ones you mean."
        if not shown:
            status, note = "refused", "No clause matches the question."
    elif s["as_of"] is None:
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
        comparisons=s.get("comparisons", []),
        trails=s.get("trails", []),
    )
