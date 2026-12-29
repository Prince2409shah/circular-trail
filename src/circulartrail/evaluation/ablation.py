"""Statistics for the reranker x links ablation (E015).

Two things are stricter here than in `ranking.paired_bootstrap`:
- questions that share a right clause are resampled together, because they are not independent;
- p-values are corrected (Holm) when several comparisons are read from the same questions.
"""

from collections.abc import Mapping, Sequence
from math import comb

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[np.float64]


def clusters(labels: Sequence[frozenset[str]]) -> list[int]:
    """One group number per question. Questions that share a right clause, also through a third
    question, get the same number."""
    parent = list(range(len(labels)))

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    first: dict[str, int] = {}
    for i, keys in enumerate(labels):
        for key in sorted(keys):
            j = first.setdefault(key, i)
            parent[root(i)] = root(j)
    return [root(i) for i in range(len(labels))]


def _group_sums(diffs: Sequence[float], groups: Sequence[int]) -> tuple[Floats, Floats]:
    ids = {g: n for n, g in enumerate(dict.fromkeys(groups))}
    index = [ids[g] for g in groups]
    sums = np.bincount(index, weights=np.asarray(diffs, dtype=np.float64))
    return sums, np.bincount(index).astype(np.float64)


def cluster_bootstrap(
    diffs: Sequence[float], groups: Sequence[int], rounds: int = 10000, seed: int = 0
) -> tuple[float, float, float, float]:
    """Mean difference, 95% interval and standard error, resampling whole groups."""
    sums, sizes = _group_sums(diffs, groups)
    picks = np.random.default_rng(seed).integers(0, len(sums), size=(rounds, len(sums)))
    means = sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return float(np.mean(diffs)), float(low), float(high), float(means.std(ddof=1))


def sign_flip_p(
    diffs: Sequence[float], groups: Sequence[int], rounds: int = 20000, seed: int = 0
) -> float:
    """Two-sided permutation test. If the two setups were equal, A and B could be swapped in any
    group without changing the picture. How often does a random swap look at least this big?"""
    sums, _ = _group_sums(diffs, groups)
    signs = np.random.default_rng(seed).choice([-1.0, 1.0], size=(rounds, len(sums)))
    seen = abs(sums.sum())
    hits = int((np.abs(signs @ sums) >= seen - 1e-12).sum())
    return (hits + 1) / (rounds + 1)


def holm(p_values: Mapping[str, float]) -> dict[str, float]:
    """Holm's correction: the chance of even one false alarm in the family stays below 5%."""
    out: dict[str, float] = {}
    worst = 0.0
    for i, (name, p) in enumerate(sorted(p_values.items(), key=lambda kv: kv[1])):
        worst = max(worst, min(1.0, p * (len(p_values) - i)))
        out[name] = worst
    return out


def mcnemar_p(only_a: int, only_b: int) -> float:
    """Exact two-sided test for yes/no results; only questions where A and B differ count."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(only_a, only_b) + 1)) / 2**n
    return min(1.0, 2 * tail)
