"""Phase 3.4: every path through the graph, with a scripted model and an in-memory index."""

from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from qdrant_client import QdrantClient

from circulartrail.answering.pipeline import SOURCES, TRACED, Answer, Links, Options, Pipeline
from circulartrail.answering.prompts import Claim, Draft, Expansion
from circulartrail.classify.intent import IntentClassifier, read_examples
from circulartrail.graph.trail import ClauseTrail, TrailReader
from circulartrail.llm.client import BadReplyError, LLMError, Reply, Usage
from circulartrail.retrieval.index import build_index
from circulartrail.retrieval.search import Retriever
from circulartrail.retrieval.units import SearchUnit
from circulartrail.storage.queries import ClauseChange, ClauseVersion
from circulartrail.verify.verifier import Item, Opinion

START, CHANGE, TODAY = date(2016, 2, 25), date(2023, 4, 28), date(2026, 12, 25)
OLD = "Owner means entitlement to more than 25 per cent of the shares"
NEW = "Owner means entitlement to more than 10 percent of the shares"
QUESTION = "What share makes someone an owner?"

NO_TERMS = Expansion(terms=[], time_words="")
NOTHING = Draft(claims=[], missing="")
GOOD = Claim(
    text="More than 10% of the shares makes an owner.",
    source="S1",
    quote="more than 10 percent of the shares",
)
INVENTED = Claim(text="Owners must be 21.", source="S1", quote="owners must be 21 years old")


class ScriptedLLM:
    """Gives the listed replies in order and remembers what it was asked."""

    def __init__(self, *replies: BaseModel | Exception) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    def ask(self, system: str, prompt: str, schema: type[Any]) -> Reply[Any]:
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        assert isinstance(reply, schema)
        return Reply(reply, Usage(100, 10), 0.001, 0.5)


class FakeEmbedder:
    dim = 2

    def query(self, text: str) -> list[float]:
        return [float(len(text)), 1.0]

    def documents(self, texts: Any) -> list[list[float]]:
        return [self.query(t) for t in texts]


class KeepsTheOrder:
    """A reranker that agrees with the search, and remembers what it was asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        self.asked.append(query)
        return [-float(i) for i in range(len(texts))]


@pytest.fixture(scope="module")
def retriever() -> Retriever:
    units = [
        SearchUnit("md", "3", OLD, OLD, START, CHANGE),
        SearchUnit("md", "3", NEW, NEW, CHANGE, None),
        *(
            SearchUnit("md", f"9({i})", f"Rule {i}", f"Rule {i}", START, None)
            for i in range(SOURCES + 4)
        ),
    ]
    client = QdrantClient(":memory:")
    build_index(client, "t", units, FakeEmbedder())
    return Retriever(client, "t", FakeEmbedder(), KeepsTheOrder())


type Ask = Callable[..., Answer]


@pytest.fixture
def ask(retriever: Retriever) -> Ask:
    def run(
        llm: ScriptedLLM,
        question: str = QUESTION,
        as_of: date | None = None,
        options: Options | None = None,
    ) -> Answer:
        answer = Pipeline(llm, retriever, options).ask(question, TODAY, as_of)
        assert not llm.replies, "the pipeline asked the model less often than expected"
        return answer

    return run


def draft(*claims: Claim, missing: str = "") -> Draft:
    return Draft(claims=list(claims), missing=missing)


def test_answered_with_the_clause_and_its_dates(ask: Ask) -> None:
    a = ask(ScriptedLLM(NO_TERMS, draft(GOOD)))
    assert (a.status, a.as_of, a.note) == ("answered", TODAY, "")
    [claim] = a.claims
    assert (claim.path, claim.valid_from, claim.valid_to) == ("3", CHANGE, None)
    assert [s.name for s in a.steps] == ["expand", "retrieve", "write"]
    assert sum(s.input_tokens for s in a.steps) == 200


def test_the_date_in_the_question_decides_what_the_model_may_read(ask: Ask) -> None:
    old = Claim(text="More than 25%.", source="S1", quote="more than 25 per cent of the shares")
    llm = ScriptedLLM(NO_TERMS, draft(old))
    a = ask(llm, "What share made someone an owner in 2020?")
    assert (a.status, a.as_of) == ("answered", date(2020, 12, 31))
    assert OLD in llm.prompts[1] and NEW not in llm.prompts[1]


def test_terms_are_added_to_the_search_not_to_the_question(ask: Ask) -> None:
    llm = ScriptedLLM(Expansion(terms=["entitlement"], time_words=""), draft(GOOD))
    a = ask(llm, "Who controls it?")
    assert a.status == "answered"
    assert "<question>Who controls it?</question>" in llm.prompts[1]


def test_partial_when_the_model_reports_a_gap(ask: Ask) -> None:
    a = ask(ScriptedLLM(NO_TERMS, draft(GOOD, missing="the rule for trusts")))
    assert (a.status, a.note) == ("partial", "Not found in the rules: the rule for trusts")


def test_partial_when_a_claim_was_removed(ask: Ask) -> None:
    a = ask(ScriptedLLM(NO_TERMS, draft(GOOD, INVENTED)))
    assert a.status == "partial" and "could not be verified" in a.note
    assert len(a.claims) == 1 and "quote is not in" in a.dropped[0]


def test_second_attempt_reads_more_sources_with_new_terms(ask: Ask) -> None:
    other = Expansion(terms=["entitlement"], time_words="")
    llm = ScriptedLLM(NO_TERMS, draft(INVENTED), other, draft(GOOD))
    a = ask(llm)
    assert a.status == "answered"  # the removed claim was in the attempt that was thrown away
    assert len(a.dropped) == 1
    assert llm.prompts[1].count("<source ") == SOURCES
    assert llm.prompts[3].count("<source ") > SOURCES


def test_refuses_after_the_second_attempt(ask: Ask) -> None:
    a = ask(ScriptedLLM(NO_TERMS, NOTHING, NO_TERMS, draft(missing="the interest rate")))
    assert (a.status, a.claims, a.note) == (
        "refused",
        [],
        "Not found in the rules: the interest rate",
    )


def test_asks_for_a_date_without_calling_the_model(ask: Ask) -> None:
    a = ask(ScriptedLLM(), "What changed after 2023?")
    assert (a.status, a.as_of, a.steps) == ("need_date", None, [])


def test_time_words_that_only_the_model_sees_lead_to_a_question(ask: Ask) -> None:
    seen = Expansion(terms=[], time_words="under the first version")
    a = ask(ScriptedLLM(seen), "Who was an owner under the first version?")
    assert a.status == "need_date" and "under the first version" in a.date_note


def test_time_words_do_not_matter_when_the_date_is_known(ask: Ask) -> None:
    seen = Expansion(terms=[], time_words="under the current version")
    question = "Who is an owner under the current version?"
    assert ask(ScriptedLLM(seen, draft(GOOD)), question, as_of=TODAY).status == "answered"


def test_time_words_that_the_model_made_up_are_ignored(ask: Ask) -> None:
    made_up = Expansion(terms=[], time_words="in the past")
    assert ask(ScriptedLLM(made_up, draft(GOOD))).status == "answered"


def test_no_rule_in_force_on_the_date(ask: Ask) -> None:
    a = ask(ScriptedLLM(NO_TERMS), as_of=date(2010, 1, 1))
    assert a.status == "refused" and "in force on 2010-01-01" in a.note


def test_unusable_expansion_searches_with_the_question_alone(ask: Ask) -> None:
    assert ask(ScriptedLLM(BadReplyError("cut off"), draft(GOOD))).status == "answered"


def test_unusable_answers_lead_to_a_refusal(ask: Ask) -> None:
    bad = BadReplyError("cut off")
    a = ask(ScriptedLLM(NO_TERMS, bad, NO_TERMS, bad))
    assert a.status == "refused" and "cut off" in a.note


def test_a_model_that_is_not_available_is_an_error_not_a_refusal(ask: Ask) -> None:
    with pytest.raises(LLMError, match="quota"):
        ask(ScriptedLLM(NO_TERMS, LLMError("quota")))


def test_without_the_date_filter_an_old_clause_gets_through(ask: Ask) -> None:
    """The baseline: what an ordinary RAG system would do."""
    llm = ScriptedLLM(NOTHING, NOTHING)
    ask(llm, options=Options(date_filter=False, expand=False))
    assert OLD in llm.prompts[0] and NEW in llm.prompts[0]


# ---- Phase 4.8: comparisons and trails ----


class FakeTrails(TrailReader):
    """Clause 3 changed on CHANGE; every other clause has no history."""

    def __init__(self) -> None:
        pass

    def trail(self, key: str, path: str, as_of: date) -> ClauseTrail:
        text, start = (NEW, CHANGE) if as_of >= CHANGE else (OLD, START)
        version = ClauseVersion(key, path, None, text if path == "3" else "same", start, None)
        change = ClauseChange("3", CHANGE, "amended", "circ", "REC.111", "inferred", "Footnote 7")
        changes = (change,) if path == "3" else ()
        return ClauseTrail(key, path, as_of, "in_force", version, changes, (), ())


@pytest.fixture(scope="module")
def links() -> Links:
    file = Path(__file__).resolve().parents[2] / "evaluation/datasets/intent_dev_v1.csv"
    return Links(FakeTrails(), IntentClassifier(read_examples(file)))


def test_a_comparison_is_shown_without_calling_the_model(
    retriever: Retriever, links: Links
) -> None:
    question = "What changed in the share of an owner between 2020 and 2024?"
    a = Pipeline(ScriptedLLM(), retriever, links=links).ask(question, TODAY)
    assert (a.status, a.as_of, a.claims) == ("compared", date(2024, 12, 31), [])
    assert [c.after.path for c in a.comparisons if c.outcome == "changed"] == ["3"]
    assert a.comparisons[0].outcome == "changed"  # changes come first
    assert a.comparisons[0].because[0].source_key == "circ"


def test_who_changed_a_rule_is_shown_without_calling_the_model(
    retriever: Retriever, links: Links
) -> None:
    a = Pipeline(ScriptedLLM(), retriever, links=links).ask("Which circular amended it?", TODAY)
    assert a.status == "traced" and len(a.trails) == TRACED and not a.claims


def test_an_answer_comes_with_the_trail_of_what_it_cites(
    retriever: Retriever, links: Links
) -> None:
    llm = ScriptedLLM(NO_TERMS, draft(GOOD))
    a = Pipeline(llm, retriever, links=links).ask(QUESTION, TODAY)
    assert a.status == "answered"
    assert [(t.path, len(t.changes)) for t in a.trails] == [("3", 1)]


def test_a_comparison_without_two_dates_is_answered_as_before(
    retriever: Retriever, links: Links
) -> None:
    a = Pipeline(ScriptedLLM(), retriever, links=links).ask("What changed until 2023?", TODAY)
    assert a.status == "need_date"


def test_the_reranker_reads_the_question_without_the_search_terms(retriever: Retriever) -> None:
    reranker = retriever._reranker
    assert isinstance(reranker, KeepsTheOrder)
    reranker.asked.clear()
    llm = ScriptedLLM(Expansion(terms=["entitlement"], time_words=""), draft(GOOD))
    Pipeline(llm, retriever).ask("Who controls it?", TODAY)
    assert reranker.asked == ["Who controls it?"]


def test_reranking_can_be_switched_off(retriever: Retriever) -> None:
    reranker = retriever._reranker
    assert isinstance(reranker, KeepsTheOrder)
    reranker.asked.clear()
    llm = ScriptedLLM(NO_TERMS, draft(GOOD))
    Pipeline(llm, retriever, Options(rerank=False)).ask("Who controls it?", TODAY)
    assert reranker.asked == []


class DoubtsEverything:
    def __init__(self) -> None:
        self.asked: list[Item] = []

    def check(self, items: Sequence[Item]) -> Opinion:
        self.asked += items
        return Opinion(["the clause says more"] * len(items))


def test_a_doubted_claim_is_shown_with_the_reason(retriever: Retriever) -> None:
    reader = DoubtsEverything()
    llm = ScriptedLLM(NO_TERMS, draft(GOOD, INVENTED))
    steps = list(Pipeline(llm, retriever, verifier=reader).stream(QUESTION, TODAY))
    assert steps[:-1] == ["understand", "retrieve", "write", "check", "verify"]
    a = steps[-1]
    assert isinstance(a, Answer)
    assert reader.asked == [Item(NEW, NEW, GOOD.text)]  # the invented claim was already removed
    assert [c.doubt for c in a.claims] == ["the clause says more"]
    assert a.steps[-1].name == "verify"


def test_the_second_reader_can_be_switched_off(retriever: Retriever) -> None:
    reader = DoubtsEverything()
    llm = ScriptedLLM(NO_TERMS, draft(GOOD))
    a = Pipeline(llm, retriever, Options(verify=False), verifier=reader).ask(QUESTION, TODAY)
    assert (reader.asked, [c.doubt for c in a.claims]) == ([], [""])
