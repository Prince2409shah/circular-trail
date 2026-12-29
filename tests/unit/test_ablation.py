"""E015: the statistics of the reranker x links ablation, on cases with a known answer."""

import pytest

from circulartrail.evaluation.ablation import (
    cluster_bootstrap,
    clusters,
    holm,
    mcnemar_p,
    sign_flip_p,
)


def test_questions_that_share_a_clause_end_up_in_one_group() -> None:
    groups = clusters([frozenset("a"), frozenset("b"), frozenset("ab"), frozenset("c")])
    assert groups[0] == groups[1] == groups[2] != groups[3]


def test_copies_of_a_question_do_not_make_the_interval_narrower() -> None:
    diffs = [0.4, -0.2, 0.3, -0.1, 0.2, 0.0]
    once = cluster_bootstrap(diffs, range(6))
    copied = cluster_bootstrap(diffs * 5, list(range(6)) * 5)
    assert copied == pytest.approx(once)


def test_sign_flip_sees_a_real_gap_and_not_a_missing_one() -> None:
    assert sign_flip_p([0.1] * 20, range(20)) < 0.001
    assert sign_flip_p([0.1, -0.1] * 10, range(20)) == 1.0
    # Five equal gains in a row: 2 of 32 sign patterns are as extreme.
    assert sign_flip_p([1.0] * 5, range(5)) == pytest.approx(2 / 32, abs=0.01)


def test_holm_by_hand() -> None:
    assert holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx(
        {"a": 0.03, "c": 0.06, "b": 0.06}
    )


def test_mcnemar_by_hand() -> None:
    assert mcnemar_p(0, 0) == 1.0
    assert mcnemar_p(0, 5) == pytest.approx(2 / 32)
    assert mcnemar_p(3, 3) == 1.0
