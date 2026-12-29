"""Ranking metrics (Phase 2.6). Each takes a ranked list and the set of right answers.

`ranked` holds one key per result, best first. Metrics look at the first k only.
"""

import random
from collections.abc import Sequence
from math import log2


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """Share of the right clauses that were found in the first k."""
    return len(relevant & set(ranked[:k])) / len(relevant)


def reciprocal_rank(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """1 / position of the first right clause: 1st -> 1.0, 2nd -> 0.5, none -> 0."""
    for rank, item in enumerate(ranked[:k], start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """Reward every right clause, less the lower it is; 1.0 means all of them on top."""
    dcg = sum(1.0 / log2(r + 1) for r, item in enumerate(ranked[:k], start=1) if item in relevant)
    ideal = sum(1.0 / log2(r + 1) for r in range(1, min(len(relevant), k) + 1))
    return dcg / ideal


def paired_bootstrap(
    a: Sequence[float], b: Sequence[float], rounds: int = 5000, seed: int = 0
) -> tuple[float, float, float]:
    """Mean of (b - a) with a 95% interval, resampling the questions.

    If the interval contains 0, this question set cannot tell the two setups apart.
    """
    diffs = [y - x for x, y in zip(a, b, strict=True)]
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(rounds))
    return sum(diffs) / n, means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]
