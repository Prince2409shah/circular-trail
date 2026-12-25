"""Phase 2.3: BM25 weights."""

from math import isclose

from circulartrail.retrieval.bm25 import (
    K1,
    average_length,
    document_vector,
    query_vector,
    term_id,
    tokenize,
)


def weight(text: str, term: str, avg_len: float) -> float:
    v = document_vector(text, avg_len)
    return dict(zip(v.indices, v.values, strict=True)).get(term_id(term), 0.0)


def test_tokenize_lowers_stems_and_joins_thousands() -> None:
    assert tokenize("Accounts of ₹50,000, V-CIP") == ["account", "of", "50000", "v", "cip"]


def test_weight_matches_the_formula_by_hand() -> None:
    # tf=1, len=avg_len -> 1 * 2.2 / (1 + 1.2 * 1) = 1.0
    assert isclose(weight("alpha beta", "alpha", 2.0), 1.0)
    # tf=2, len=2, avg=2 -> 2 * 2.2 / (2 + 1.2) = 1.375: twice the words, not twice the score
    assert isclose(weight("alpha alpha", "alpha", 2.0), 1.375)


def test_repeating_a_word_has_a_ceiling() -> None:
    assert weight("alpha " * 500, "alpha", 500.0) < K1 + 1


def test_longer_document_scores_lower_for_the_same_mention() -> None:
    assert weight("alpha beta", "alpha", 5.0) > weight("alpha " + "beta " * 20, "alpha", 5.0)


def test_query_counts_each_term_once_and_empty_text_is_safe() -> None:
    assert query_vector("records record RECORDS").values == [1.0]
    assert query_vector("?!").indices == [] and document_vector("", 0.0).indices == []
    assert average_length([]) == 0.0 and average_length(["a b", "a b c d"]) == 3.0
