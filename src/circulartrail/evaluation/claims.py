"""Measure how well a checker finds claims that their clause does not support (Phase 6.1).

The "positive" class is the wrong claim, because that is what a checker looks for:
precision = how many of the removed claims were really wrong, recall = how many wrong ones it found.
"""

import csv
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from random import Random

import numpy as np
from sklearn.metrics import cohen_kappa_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

FOLDS = 5
ROUNDS = 2000
MAX_FALSE_ALARMS = 0.05  # a checker that removes more right claims than this does harm


@dataclass(frozen=True)
class LabelledClaim:
    id: str
    instrument_key: str
    path: str
    as_of: date
    claim: str
    quote: str
    wrong: bool  # the clause does not support it
    origin: str  # "gemini" = from a real answer, "written" = made up for this test
    kind: str  # what is wrong with it
    verified: bool


def read_claims(path: Path) -> list[LabelledClaim]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if bad := {r["label"] for r in rows} - {"supported", "unsupported"}:
        raise ValueError(f"unknown labels: {', '.join(sorted(bad))}")
    return [
        LabelledClaim(
            id=r["id"],
            instrument_key=r["instrument_key"],
            path=r["path"],
            as_of=date.fromisoformat(r["as_of"]),
            claim=r["claim"],
            quote=r["quote"],
            wrong=r["label"] == "unsupported",
            origin=r["origin"],
            kind=r["kind"],
            verified=r["status"] == "verified",
        )
        for r in rows
    ]


@dataclass(frozen=True)
class Counts:
    found: int  # wrong claims that were flagged
    missed: int
    false_alarms: int  # right claims that were flagged
    passed: int

    @property
    def recall(self) -> float:
        return self.found / (self.found + self.missed)

    @property
    def false_alarm_rate(self) -> float:
        return self.false_alarms / (self.false_alarms + self.passed)

    @property
    def precision(self) -> float | None:
        flagged = self.found + self.false_alarms
        return self.found / flagged if flagged else None


def count(wrong: Sequence[bool], flagged: Sequence[bool]) -> Counts:
    pairs = list(zip(wrong, flagged, strict=True))
    return Counts(
        found=sum(w and f for w, f in pairs),
        missed=sum(w and not f for w, f in pairs),
        false_alarms=sum(f and not w for w, f in pairs),
        passed=sum(not w and not f for w, f in pairs),
    )


def threshold(wrong: Sequence[bool], doubt: Sequence[float]) -> float:
    """The lowest limit that keeps false alarms within MAX_FALSE_ALARMS. Flag doubt > limit."""
    right = sorted((d for w, d in zip(wrong, doubt, strict=True) if not w), reverse=True)
    return right[int(MAX_FALSE_ALARMS * len(right))]


def cross_validate(
    wrong: Sequence[bool], doubt: Sequence[float], topics: Sequence[str]
) -> list[bool]:
    """Flag each claim with a limit that was chosen on claims about other topics."""
    flagged = [False] * len(wrong)
    folds = StratifiedGroupKFold(FOLDS, shuffle=True, random_state=0)
    for train, test in folds.split(np.zeros(len(wrong)), wrong, topics):
        limit = threshold([wrong[i] for i in train], [doubt[i] for i in train])
        for i in test:
            flagged[i] = doubt[i] > limit
    return flagged


def auc_interval(
    wrong: Sequence[bool], doubt: Sequence[float], topics: Sequence[str]
) -> tuple[float, float, float]:
    """The chance that a wrong claim looks more doubtful than a right one, with a 95% interval.

    0.5 is guessing. Whole topics are drawn, because claims about one clause are alike.
    """
    members: dict[str, list[int]] = {}
    for i, t in enumerate(topics):
        members.setdefault(t, []).append(i)
    names, rng = sorted(members), Random(0)
    values: list[float] = []
    while len(values) < ROUNDS:
        drawn = [i for t in rng.choices(names, k=len(names)) for i in members[t]]
        truth = [wrong[i] for i in drawn]
        if len(set(truth)) == 2:
            values.append(float(roc_auc_score(truth, [doubt[i] for i in drawn])))
    values.sort()
    low, high = values[int(0.025 * ROUNDS)], values[int(0.975 * ROUNDS) - 1]
    return float(roc_auc_score(wrong, doubt)), low, high


def kappa(a: Sequence[bool], b: Sequence[bool]) -> float:
    """Cohen's kappa: agreement beyond what chance alone would give. 1 = always, 0 = chance."""
    return float(cohen_kappa_score(a, b))


def precision_at(share_wrong: float, recall: float, false_alarm_rate: float) -> float:
    """How many flagged claims would really be wrong, if this share of all claims is wrong."""
    hits = share_wrong * recall
    alarms = (1 - share_wrong) * false_alarm_rate
    return hits / (hits + alarms) if hits + alarms else 0.0
