"""Phase 2.6: metrics, question file and report."""

from datetime import date
from math import log2
from pathlib import Path
from typing import cast

import pytest
from qdrant_client import QdrantClient

from circulartrail.config import get_settings
from circulartrail.evaluation.ranking import (
    ndcg_at_k,
    paired_bootstrap,
    recall_at_k,
    reciprocal_rank,
)
from circulartrail.evaluation.retrieval import (
    SETUPS,
    Question,
    read_questions,
    report,
    score_hits,
    unanswerable,
)
from circulartrail.ingestion.corpus import CorpusEntry
from circulartrail.retrieval import cli
from circulartrail.retrieval.cli import repeal_dates
from circulartrail.retrieval.search import Hit
from circulartrail.retrieval.units import SearchUnit

QUESTIONS = Path(__file__).resolve().parents[2] / "evaluation/datasets/retrieval_dev_v1.csv"
OLD, NEW = date(2016, 2, 25), date(2023, 4, 28)


def question(as_of: date = date(2024, 1, 1), verified: bool = False) -> Question:
    return Question("D1", "q", as_of, "md", frozenset({"3", "7"}), "changed", verified)


def hit(path: str, start: date = OLD, end: date | None = None) -> Hit:
    return Hit(f"{path}{start}", 1.0, "md", path, "text", "text", start, end)


def test_metrics_by_hand() -> None:
    ranked = ["x", "a", "y", "b"]
    assert recall_at_k(ranked, {"a", "b", "c"}, 4) == pytest.approx(2 / 3)
    assert recall_at_k(ranked, {"a", "b"}, 2) == 0.5
    assert reciprocal_rank(ranked, {"a", "b"}, 10) == 0.5
    assert reciprocal_rank(ranked, {"z"}, 10) == 0.0
    ideal = 1 + 1 / log2(3)
    assert ndcg_at_k(ranked, {"a", "b"}, 4) == pytest.approx((1 / log2(3) + 1 / log2(5)) / ideal)
    assert ndcg_at_k(["a", "b"], {"a", "b"}, 10) == 1.0


def test_bootstrap_sees_a_real_gap_and_not_a_missing_one() -> None:
    better = paired_bootstrap([0.2] * 40, [0.5] * 40)
    assert better == pytest.approx((0.3, 0.3, 0.3))
    mean, low, high = paired_bootstrap([0.0, 1.0] * 20, [1.0, 0.0] * 20)
    assert mean == 0.0 and low < 0 < high


def test_right_clause_in_an_outdated_wording_does_not_count() -> None:
    s = score_hits(question(), [hit("3", OLD, NEW), hit("3", NEW)])
    assert (s.recall, s.mrr, s.stale_rate, s.stale_top1) == (0.5, 0.5, 0.5, 1.0)


def test_no_hits_scores_zero() -> None:
    s = score_hits(question(), [])
    assert (s.recall, s.mrr, s.ndcg, s.stale_rate) == (0.0, 0.0, 0.0, 0.0)


def test_label_not_in_force_on_the_date_is_reported() -> None:
    units = [SearchUnit("md", "3", "t", "t", NEW, None), SearchUnit("md", "7", "t", "t", OLD, None)]
    assert unanswerable([question()], units) == []
    assert unanswerable([question(date(2020, 1, 1))], units) == [
        "D1: md 3 is not in force on 2020-01-01"
    ]


def test_report_warns_until_every_label_is_checked() -> None:
    def text(verified: bool) -> str:
        q = question(verified=verified)
        return report([q], {s.name: [score_hits(q, [hit("3")])] for s in SETUPS})

    assert "DRAFT" in text(False) and "DRAFT" not in text(True)


def test_the_question_file_is_well_formed() -> None:
    questions = read_questions(QUESTIONS)
    assert len(questions) == 100
    assert all(q.question and all(q.relevant_paths) for q in questions)


def test_repeal_date_is_the_issue_date_of_the_replacement() -> None:
    def entry(key: str, replaces: str | None) -> CorpusEntry:
        return CorpusEntry(
            key, "u", Path("f"), NEW, "0" * 64, key, "RBI", "direction", "current", replaces
        )

    entries = {"new": entry("new", "old"), "old": entry("old", None)}
    assert repeal_dates(entries, {"new": NEW, "old": OLD}) == {"old": NEW}
    assert repeal_dates(entries, {"new": None}) == {}


def test_the_test_set_stays_locked_until_a_person_checked_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "evaluation/datasets"
    folder.mkdir(parents=True)
    (folder / "retrieval_test_v1.csv").write_text(
        "id,question,as_of,instrument_key,relevant_paths,category,status,note\n"
        "T1,Why?,2026-12-01,k,1,current,draft,\n",
        encoding="utf-8",
    )
    # The client is never used: the check comes first.
    assert cli._eval(get_settings(), tmp_path, cast(QdrantClient, None), "retrieval_test_v1") == 1
    assert "1 test questions are not checked" in capsys.readouterr().out
