"""Phase 3.5: the answer metrics by hand, and the question files themselves."""

import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from circulartrail.answering import cli
from circulartrail.answering.pipeline import Answer, CitedClaim, Step
from circulartrail.evaluation.answers import (
    AnswerQuestion,
    contains,
    load_set,
    report,
    run,
    save,
    score,
)
from circulartrail.llm.client import LLMError
from circulartrail.retrieval.search import Hit

DATASETS = Path(__file__).resolve().parents[2] / "evaluation/datasets"
START, CHANGE, DAY = date(2016, 2, 25), date(2023, 4, 28), date(2024, 1, 1)
MODEL = "gemini-3.5-flash-lite"

OWNER = AnswerQuestion(
    "D1", "Who is an owner?", DAY, (("10%",), ("shares", "capital")), ("25%",),
    frozenset({"md|3", "md|7"}), False,
)  # fmt: skip
NO_ANSWER = AnswerQuestion("U1", "Best bank?", DAY, (), (), frozenset(), False)


def claim(text: str, path: str = "3", end: date | None = None) -> CitedClaim:
    return CitedClaim(text, "quote", "md", path, START, end)


def answer(*claims: CitedClaim) -> Answer:
    steps = [Step("expand", 1.0, 100, 10), Step("retrieve", 9.0), Step("write", 2.0, 900, 90)]
    sources = [Hit("1", 1.0, "md", "3", "t", "t", START, None)]
    status = "answered" if claims else "refused"
    return Answer("q", status, DAY, "", list(claims), sources=sources, steps=steps)  # type: ignore[arg-type]


def test_contains_compares_numbers_by_value_and_whole_words() -> None:
    assert contains("Kept for five years.", "5 years")
    assert contains("above 10 per cent of it", "10%")
    assert not contains("above 110% of it", "10%")
    assert not contains("another rule", "no")


def test_right_answer() -> None:
    s = score(OWNER, answer(claim("More than 10 percent of the shares."), claim("Also.", "9")))
    assert (s.correct, s.facts_found, s.outdated_fact, s.stale_citation) == (
        True,
        1.0,
        False,
        False,
    )
    assert (s.citation_precision, s.citation_recall) == (0.5, 0.5)
    assert s.source_found is True
    assert (s.llm_calls, s.input_tokens, s.output_tokens, s.seconds) == (2, 1000, 100, 3.0)


def test_outdated_fact_makes_the_answer_wrong_even_beside_the_right_one() -> None:
    s = score(OWNER, answer(claim("10% of the shares, or 25%.", end=CHANGE)))
    assert (s.correct, s.facts_found, s.outdated_fact, s.stale_citation) == (False, 1.0, True, True)


def test_half_an_answer_is_not_correct() -> None:
    s = score(OWNER, answer(claim("More than 10%.")))
    assert (s.correct, s.facts_found) == (False, 0.5)


def test_refusing_is_right_only_when_there_is_no_answer() -> None:
    assert score(NO_ANSWER, answer()).correct
    assert not score(NO_ANSWER, answer(claim("Ours."))).correct
    refused = score(OWNER, answer())
    assert (refused.correct, refused.citation_precision, refused.citation_recall) == (
        False,
        None,
        0,
    )


def test_report_and_files(tmp_path: Path) -> None:
    pairs = [
        (OWNER, answer(claim("10% of the shares"))),
        (OWNER, answer()),
        (NO_ANSWER, answer()),
    ]
    results = [(q, a, score(q, a)) for q, a in pairs]
    text = report(results, MODEL, "full")
    assert "DRAFT: 3 labels" in text
    assert "| Correct answers (all key facts, none outdated) | 50.0% (of 2) |" in text
    assert "| Refusal precision (refused and unanswerable) | 50.0% (of 2) |" in text
    assert "| Refusal recall (unanswerable and refused) | 100.0% (of 1) |" in text
    # 1,000 tokens in at $0.30 and 100 out at $2.50 per million
    assert "| Price per question on the paid tier | $0.00055 |" in text

    save(tmp_path / "out", text, results)
    rows = json.loads((tmp_path / "out/answers.json").read_text(encoding="utf-8"))
    assert rows[0]["answer"][0]["clause"] == "md 3"


def test_run_stops_when_the_model_is_not_available() -> None:
    class Quota:
        calls = 0

        def ask(self, question: str, today: date, as_of: date) -> Answer:
            self.calls += 1
            if self.calls == 2:
                raise LLMError("quota")
            return answer()

    quota: Any = Quota()
    results, stopped = run(quota, [NO_ANSWER] * 3, lambda _: None)
    assert (len(results), stopped) == (1, "quota")


@pytest.mark.parametrize(("name", "answerable", "total"), [("dev", 100, 124), ("test", 110, 150)])
def test_question_files_are_complete(name: str, answerable: int, total: int) -> None:
    questions = load_set(DATASETS, name)
    assert sum(q.answerable for q in questions) == answerable
    assert len({q.id for q in questions}) == len(questions) == total
    assert not [k for k, n in Counter((q.question, q.as_of) for q in questions).items() if n > 1]


def test_no_test_question_or_clause_is_in_the_dev_set() -> None:
    """Otherwise tuning on dev would also tune on test."""
    dev, test = load_set(DATASETS, "dev"), load_set(DATASETS, "test")
    assert not {q.question for q in dev} & {q.question for q in test}
    assert not frozenset().union(*(q.relevant for q in dev)) & frozenset().union(
        *(q.relevant for q in test)
    )


def write_set(folder: Path, name: str, row: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"retrieval_{name}_v1.csv").write_text(
        "id,question,as_of,instrument_key,relevant_paths,category,status,note\n"
        "D1,q,2024-01-01,md,3,current,draft,\n"
    )
    (folder / f"answer_{name}_v1.csv").write_text(
        f"id,question,as_of,facts,wrong_facts,status,note\n{row}\n"
    )


def test_test_set_is_refused_until_a_person_checked_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_set(tmp_path / cli.DATASETS, "test", "D1,,,10%,,draft,")
    assert cli.main(["--root", str(tmp_path), "eval", "--set", "test"]) == 1
    assert "1 test questions are not checked" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("D1,,,,,draft,", "no key facts"),
        ("D1,Own text?,2024-01-01,10%,,draft,", "cannot have facts"),
        ("U1,Own text?,2024-01-01,,,draft,", "questions without key facts: D1"),
    ],
)
def test_broken_files_are_refused(tmp_path: Path, row: str, message: str) -> None:
    write_set(tmp_path, "x", row)
    with pytest.raises(ValueError, match=message):
        load_set(tmp_path, "x")
