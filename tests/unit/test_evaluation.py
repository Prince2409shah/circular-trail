"""Scoring for the footnote relation gold set."""

from datetime import date
from pathlib import Path

import pytest

from circulartrail.evaluation.make_gold_template import sample
from circulartrail.evaluation.relations import Edge, Score, read_gold, score, source_key


def test_scores_from_counts() -> None:
    s = Score(tp=8, fp=2, fn=0)
    assert (s.precision, s.recall) == (0.8, 1.0)
    assert s.f1 == pytest.approx(2 * 0.8 / 1.8)
    assert Score(0, 0, 0).f1 == 0.0


@pytest.mark.parametrize(
    ("written", "key"),
    [
        ("DOR.AML.REC.No.111/14.01.001/2023-24", "rbi-circ-dor-aml-rec-111-2023-24"),
        ("G.S.R. 538(E)", "goi-gsr-538e"),
        ("amendment dated April 20, 2018", "rbi-amendment-2018-04-20"),
        ("12497", "rbi-notification-12497"),
    ],
)
def test_labeller_spellings_map_to_extractor_keys(written: str, key: str) -> None:
    assert source_key(written) == key


def test_strict_match_counts_a_wrong_date_as_both_fp_and_fn() -> None:
    gold: set[Edge] = {("1", "3", "amended", "k", date(2023, 10, 17))}
    pred: set[Edge] = {("1", "3", "amended", "k", date(2023, 10, 18))}
    assert score(gold, pred) == Score(tp=0, fp=1, fn=1)


def test_score_by_kind_ignores_other_kinds() -> None:
    gold: set[Edge] = {("1", "3", "amended", "k", None), ("2", "4", "deleted", "k", None)}
    assert score(gold, gold, "deleted") == Score(tp=1, fp=0, fn=0)


def test_read_gold_skips_unlabelled_and_none_rows(tmp_path: Path) -> None:
    p = tmp_path / "g.csv"
    p.write_text(
        "footnote,target_path,change_kind,source_ref,effective_on,notes\n"
        "1,3,amended,DOR.AML.REC.111/14.01.001/2023-24,2023-10-17,\n"
        "1,4,amended,DOR.AML.REC.111/14.01.001/2023-24,2023-10-17,on two clauses\n"
        "2,,none,,,a plain note\n"
        "3,,,,,\n",
        encoding="utf-8",
    )
    labelled, edges, unlabelled = read_gold(p)
    assert labelled == {"1", "2"}
    assert len(edges) == 2
    assert unlabelled == 1


def test_sample_is_fixed_and_sorted() -> None:
    a = sample(165)
    assert a == sample(165)
    assert len(a) == 100 and a == sorted(a) and len(set(a)) == 100
