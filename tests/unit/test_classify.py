"""Phase 4.6-4.7: the classifiers and their evaluation."""

from datetime import date
from pathlib import Path

import pytest

from circulartrail.classify.answerable import signals
from circulartrail.classify.intent import (
    INTENTS,
    Example,
    IntentClassifier,
    by_keywords,
    read_examples,
)
from circulartrail.evaluation.answers import load_set
from circulartrail.evaluation.classifiers import (
    Result,
    answerable_report,
    cross_validate,
    intent_report,
)
from circulartrail.retrieval.search import Hit

DATASETS = Path(__file__).resolve().parents[2] / "evaluation" / "datasets"


@pytest.fixture(scope="module")
def examples() -> list[Example]:
    return read_examples(DATASETS / "intent_dev_v1.csv")


def test_the_example_file(examples: list[Example]) -> None:
    assert len({e.id for e in examples}) == len({e.question.lower() for e in examples})
    assert {e.intent for e in examples} == set(INTENTS)


def test_no_training_question_is_an_evaluation_question(examples: list[Example]) -> None:
    ours = {e.question.lower() for e in examples}
    for name in ("dev", "test"):
        assert not ours & {q.question.lower() for q in load_set(DATASETS, name)}


def test_unknown_intent_is_an_error(tmp_path: Path) -> None:
    file = tmp_path / "x.csv"
    file.write_text("id,question,intent,topic,status\nI1,Hi,hello,x,draft\n", encoding="utf-8")
    with pytest.raises(ValueError, match="I1"):
        read_examples(file)


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("How long must an NBFC keep records?", "rule"),
        ("What changed in the KYC refresh rule between 2019 and 2023?", "compare"),
        ("Which circular amended the KYC refresh rule?", "history"),
    ],
)
def test_clear_questions(examples: list[Example], question: str, intent: str) -> None:
    kind, chance = IntentClassifier(examples).predict(question)
    assert kind == intent and 0.25 < chance <= 1
    assert by_keywords(question) == intent


def test_every_topic_is_predicted_by_a_model_that_did_not_see_it(examples: list[Example]) -> None:
    result = cross_validate(examples)
    truth = [e.intent for e in examples]
    assert len(result.predicted) == len(examples) and "" not in result.predicted
    always = Result('always "rule"', ["rule"] * len(examples), [0.0] * len(examples))
    assert result.macro_f1(truth) > always.macro_f1(truth) + 0.3
    text = intent_report(examples, [always, result])
    assert "checked by a person: 0" in text


def test_macro_f1_counts_every_intent_equally() -> None:
    truth = ["rule"] * 97 + ["compare", "history", "other"]
    lazy = Result("lazy", ["rule"] * 100, [0.0] * 100)
    assert lazy.macro_f1(truth) == pytest.approx(0.246, abs=0.001)  # though 97% are right


def hit(id_: str, score: float, text: str) -> Hit:
    return Hit(id_, score, "md", id_, text, text, date(2016, 2, 25), None)


def test_signals() -> None:
    s = signals(
        "records kept?", [hit("1", 0.8, "x"), hit("2", 0.5, "x")], [hit("1", 6.0, "records")]
    )
    assert (s.meaning, s.words, s.overlap, s.agreement) == (0.8, 3.0, 0.5, 0.1)
    assert s.meaning_drop == pytest.approx(0.3)
    empty = signals("records kept?", [], [])
    assert (empty.meaning, empty.words, empty.overlap) == (0.0, 0.0, 0.0)


def test_answerable_report_on_a_signal_that_separates_perfectly() -> None:
    truth = [True] * 30 + [False] * 10
    rows = [(float(a), float(i % 2), 0.0, 0.0, 0.0) for i, a in enumerate(truth)]
    text = answerable_report(rows, truth)
    assert "| all signals, logistic regression | 1.000 | 10 of 10 |" in text
    assert "| words | 0.500 | 0 of 10 |" in text
