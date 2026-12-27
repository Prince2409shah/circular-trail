"""Phase 5.1-5.3: topics, folds, training questions and hard negatives. No model is called."""

import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from circulartrail.config import Settings
from circulartrail.evaluation.retrieval import Question
from circulartrail.llm.client import BadReplyError, Reply, Usage
from circulartrail.retrieval.units import SearchUnit
from circulartrail.training import cli
from circulartrail.training.pairs import make_examples, rules
from circulartrail.training.questions import (
    PER_CALL,
    Batch,
    ClauseQuestions,
    TrainingQuestion,
    choose,
    read,
    save,
    usable,
    write_questions,
)
from circulartrail.training.topics import make_folds, paragraph, topics

OLD, NEW = "md-2016", "md-2025"
START, CUT = date(2016, 2, 25), date(2025, 11, 28)
LONG = "The company shall keep the records of each customer for at least five years after the end"


def unit(key: str, path: str, text: str, start: date, end: date | None = None) -> SearchUnit:
    return SearchUnit(key, path, text, text, start, end)


UNITS = [
    unit(OLD, "10(a)", f"{LONG} of the relationship.", START, date(2020, 1, 1)),
    unit(OLD, "10(a)", f"{LONG} of the business relationship.", date(2020, 1, 1), CUT),
    unit(OLD, "10(b)", f"{LONG} of an occasional transaction.", START, CUT),
    unit(
        OLD, "11", "Video calls with customers are recorded and stored on servers in India.", START
    ),
    unit(NEW, "70(a)", f"{LONG} of the business relationship, in any form.", CUT),
    unit(
        NEW, "80", "Video calls with customers are recorded, and stored on servers in India!", CUT
    ),
    unit(NEW, "90", "Gold", CUT),
]
SAME_RULE = [((OLD, "10(a)"), (NEW, "70(a)"))]


def question(qid: str, key: str, *paths: str) -> Question:
    return Question(qid, "?", CUT, key, frozenset(paths), "current", False)


@pytest.mark.parametrize(
    ("path", "outer"), [("16(a)(ii)", "16"), ("Annex I/(A)", "Annex I"), ("5A(b)", "5A")]
)
def test_paragraph_is_the_outermost_level(path: str, outer: str) -> None:
    assert paragraph(path) == outer


def test_a_topic_holds_the_whole_paragraph_and_its_copies() -> None:
    topic = topics(UNITS, SAME_RULE)
    assert topic[OLD, "10"] == topic[NEW, "70"]  # linked as the same rule
    assert topic[OLD, "11"] == topic[NEW, "80"]  # the same words, whatever the punctuation
    assert len({topic[OLD, "10"], topic[OLD, "11"], topic[NEW, "90"]}) == 3


def test_no_topic_is_in_two_folds() -> None:
    questions = [
        question("A", OLD, "10(a)"),
        question("B", NEW, "70(a)"),  # the same rule as A
        question("C", OLD, "11"),
        question("D", NEW, "90"),
    ]
    folds = make_folds(questions, topics(UNITS, SAME_RULE), 3)
    assert folds.of_question["A"] == folds.of_question["B"]
    assert len(set(folds.of_question.values())) == 3


def test_a_question_about_two_topics_keeps_them_together() -> None:
    questions = [question("A", NEW, "80", "90"), question("B", OLD, "11"), question("C", NEW, "90")]
    folds = make_folds(questions, topics(UNITS, SAME_RULE), 3)
    assert len(set(folds.of_question.values())) == 1


def test_one_unit_per_wording_and_no_short_ones() -> None:
    chosen = choose(UNITS)
    assert [(u.instrument_key, u.path) for u in chosen] == [
        (OLD, "10(a)"),
        (OLD, "10(a)"),
        (OLD, "10(b)"),
        (NEW, "70(a)"),
        (NEW, "80"),  # newer than its copy in 11
    ]


class FakeLLM:
    def __init__(self, *items: ClauseQuestions, fail_first: bool = False) -> None:
        self.items = list(items)
        self.fail = fail_first
        self.prompts: list[str] = []

    def ask[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> Reply[T]:
        self.prompts.append(prompt)
        if self.fail:
            self.fail = False
            raise BadReplyError("cut off")
        value = schema.model_validate(Batch(items=self.items).model_dump())
        return Reply(value, Usage(1, 1), 0.0, 0.0)


def items(clause: int, plain: str = "How long are records kept?") -> ClauseQuestions:
    return ClauseQuestions(
        clause=clause,
        plain=plain,
        keywords="keep customer records",
        situation="A customer left us.  May we delete the file?",
    )


def test_questions_are_tied_to_the_clause_and_its_version() -> None:
    [(done, written)] = write_questions(FakeLLM(items(2)), UNITS[:3])
    assert done == 3
    assert {(q.path, q.valid_from) for q in written} == {("10(a)", date(2020, 1, 1))}
    assert [q.style for q in written] == ["plain", "keywords", "situation"]
    assert "  " not in written[2].question


def test_unknown_or_repeated_clause_numbers_are_ignored() -> None:
    [(_, written)] = write_questions(FakeLLM(items(9), items(0), items(1), items(1)), UNITS[:3])
    assert len(written) == 3


def test_a_useless_reply_costs_one_batch_only() -> None:
    many = UNITS[:3] * PER_CALL
    steps = list(write_questions(FakeLLM(items(1), fail_first=True), many))
    assert [len(written) for _, written in steps] == [0, 3, 3]


@pytest.mark.parametrize(
    "text", ["What does paragraph 12 say?", "What is said in this Circular?", "KYC rules"]
)
def test_questions_that_no_user_would_type_are_dropped(text: str) -> None:
    assert not usable(text)


def test_questions_survive_saving(tmp_path: Path) -> None:
    q = [TrainingQuestion(OLD, "10(a)", START, "plain", 'Is "five years", counted from the end?')]
    save(tmp_path / "q.csv", q)
    assert read(tmp_path / "q.csv") == q


def test_a_wrong_answer_never_states_the_same_rule() -> None:
    q = TrainingQuestion(OLD, "10(a)", date(2020, 1, 1), "plain", "How long are records kept?")
    parent = unit(OLD, "10", "Keeping records", START)
    units = [*UNITS, parent]
    [e] = make_examples(
        [q], units, rules(units, SAME_RULE), lambda _q, _d: [u.id for u in units], date(2026, 1, 1)
    )
    by_id = {u.id: u for u in units}
    assert by_id[e.positive].text == UNITS[1].text
    # Not: its other versions, its copy in the new direction, or the paragraph that holds it.
    assert {by_id[i].path for i in e.negatives} == {"10(b)", "11", "80", "90"}


def test_the_dated_example_is_right_on_its_day() -> None:
    q = TrainingQuestion(NEW, "70(a)", CUT, "plain", "How long are records kept?")
    rule_of = rules(UNITS, SAME_RULE)
    by_id = {u.id: u for u in UNITS}
    days = set()
    for seed in range(20):
        [e] = make_examples([q], UNITS, rule_of, lambda _q, _d: [], date(2026, 12, 25), seed)
        days.add(by_id[e.dated_positive].valid_from)
        assert by_id[e.dated_positive].in_force_on(e.as_of)
        assert len(e.outdated) == 2
        assert not any(by_id[i].in_force_on(e.as_of) for i in e.outdated)
    assert len(days) == 3  # every version of the rule gets its turn


def test_the_export_never_trains_on_what_a_fold_is_tested_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reads the three files as the notebook does, with the database and the search replaced."""
    tested = [
        question("A", OLD, "10(a)"),
        question("C", OLD, "11"),
        question("D", NEW, "90"),
    ]
    written = [
        TrainingQuestion(u.instrument_key, u.path, u.valid_from, "plain", f"About {u.id}?")
        for u in UNITS
    ]
    for name in ("make_engine", "make_session_factory", "FastEmbedder", "QdrantClient"):
        monkeypatch.setattr(cli, name, MagicMock())
    monkeypatch.setattr(cli, "load_units", lambda *_, **__: UNITS)
    monkeypatch.setattr(cli, "same_rule_pairs", lambda _: SAME_RULE)
    monkeypatch.setattr(cli, "evaluation_questions", lambda _: tested)
    monkeypatch.setattr(cli, "read", lambda _: written)
    search = MagicMock()
    search.return_value.search.return_value = UNITS
    monkeypatch.setattr(cli, "Retriever", search)

    cli._export(Settings(), tmp_path)

    def lines(name: str) -> list[dict[str, object]]:
        text = (tmp_path / cli.EXPORT / name).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    clause = {u.id: (u.instrument_key, paragraph(u.path)) for u in UNITS}
    fold_of_clause = {u["id"]: u["fold"] for u in lines("units.jsonl")}
    examples = lines("examples.jsonl")
    assert len(examples) == len(UNITS)
    # Written by hand: the paragraphs that say the same as the ones each question is about.
    forbidden = {
        "A": {(OLD, "10"), (NEW, "70")},  # its other versions, 10(b), and its copy of 2025
        "C": {(OLD, "11"), (NEW, "80")},  # the same words in the other direction
        "D": {(NEW, "90")},
    }
    for q in lines("questions.jsonl"):
        trained = {clause[str(e["positive"])] for e in examples if e["fold"] != q["fold"]}
        assert trained
        assert not trained & forbidden[str(q["id"])]
        # The notebook drops a wrong answer by the fold of its clause, so that must be right too.
        held_out = {clause[str(i)] for i, fold in fold_of_clause.items() if fold == q["fold"]}
        assert forbidden[str(q["id"])] <= held_out
