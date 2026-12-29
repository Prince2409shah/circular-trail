"""Measure the two classifiers by cross-validation (Phase 4.6-4.7)."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from statistics import median
from typing import Any

import numpy as np
from sklearn.metrics import brier_score_loss, f1_score, roc_auc_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedGroupKFold

from circulartrail.classify import answerable
from circulartrail.classify.intent import INTENTS, Example, IntentClassifier
from circulartrail.evaluation.ranking import paired_bootstrap

FOLDS = 5
SEED = 0


@dataclass(frozen=True)
class Result:
    name: str
    predicted: list[str]
    seconds: list[float]  # per question

    def macro_f1(self, truth: Sequence[str]) -> float:
        """The mean of the four F1 scores, so a rare intent counts as much as a common one."""
        return float(
            f1_score(truth, self.predicted, labels=INTENTS, average="macro", zero_division=0)
        )


def timed(name: str, predict: Callable[[str], str], questions: Sequence[str]) -> Result:
    predicted, seconds = [], []
    for q in questions:
        begin = time.perf_counter()
        predicted.append(predict(q))
        seconds.append(time.perf_counter() - begin)
    return Result(name, predicted, seconds)


def _kind(model: IntentClassifier, question: str) -> str:
    return model.predict(question)[0]


def cross_validate(examples: Sequence[Example]) -> Result:
    """Every question is predicted by a model that saw no question of the same topic."""
    questions = [e.question for e in examples]
    labels = [e.intent for e in examples]
    folds = StratifiedGroupKFold(FOLDS, shuffle=True, random_state=SEED)
    predicted = [""] * len(examples)
    seconds = [0.0] * len(examples)
    for train, test in folds.split(questions, labels, [e.topic for e in examples]):
        model = IntentClassifier([examples[i] for i in train])
        part = timed("", partial(_kind, model), [questions[i] for i in test])
        for i, p, s in zip(test, part.predicted, part.seconds, strict=True):
            predicted[i], seconds[i] = p, s
    return Result("TF-IDF + logistic regression", predicted, seconds)


def intent_report(examples: Sequence[Example], results: Sequence[Result]) -> str:
    truth = [e.intent for e in examples]
    verified = sum(e.verified for e in examples)
    lines = [
        f"Questions: {len(examples)}, checked by a person: {verified}. They were written for this "
        "test, not collected from users.",
        "",
        "| Method | Macro F1 | " + " | ".join(f"F1 {i}" for i in INTENTS) + " | Median time |",
        "|---" * (len(INTENTS) + 3) + "|",
    ]
    for r in results:
        each = f1_score(truth, r.predicted, labels=INTENTS, average=None, zero_division=0)
        cells = " | ".join(f"{x:.2f}" for x in each)
        lines.append(
            f"| {r.name} | {r.macro_f1(truth):.3f} | {cells} | {1000 * median(r.seconds):.1f} ms |"
        )
    chosen = next(r for r in results if r.name.startswith("TF-IDF"))
    right = [float(a == b) for a, b in zip(truth, chosen.predicted, strict=True)]
    lines += ["", "| Share of right answers, compared with TF-IDF | Difference | 95% interval |"]
    lines.append("|---|---|---|")
    for r in results:
        if r is not chosen:
            other = [float(a == b) for a, b in zip(truth, r.predicted, strict=True)]
            d, low, high = paired_bootstrap(right, other)
            lines.append(f"| {r.name} | {d:+.3f} | {low:+.3f} to {high:+.3f} |")
    lines += ["", "Wrong predictions of TF-IDF + logistic regression:"]
    lines += [
        f"- {e.id} {e.question} ({e.intent}, predicted {p})"
        for e, p in zip(examples, chosen.predicted, strict=True)
        if e.intent != p
    ]
    return "\n".join(lines)


def answerable_report(rows: Sequence[tuple[float, ...]], truth: Sequence[bool]) -> str:
    """Compare the classifier with its best single input, on questions it was not trained on."""
    x, y = np.array(rows), np.array(truth, dtype=int)
    folds = RepeatedStratifiedKFold(n_splits=FOLDS, n_repeats=20, random_state=SEED)
    total = np.zeros(len(y))
    for train, test in folds.split(x, y):
        model = answerable.make_model().fit(x[train], y[train])
        total[test] += model.predict_proba(x[test])[:, 1]
    chance = total / folds.get_n_splits() * FOLDS

    lines = [
        f"Questions: {len(y)}, of which {int(y.sum())} can be answered. DRAFT labels.",
        "",
        "| Signal | ROC AUC | Unanswerable caught when no answerable question is lost |",
        "|---|---|---|",
    ]
    names = list(answerable.Signals.__dataclass_fields__)
    columns: list[tuple[str, Any]] = [
        ("all signals, logistic regression", chance),
        *((name, x[:, i]) for i, name in enumerate(names)),
    ]
    for name, values in columns:
        caught = int((values[y == 0] < values[y == 1].min()).sum())
        lines.append(f"| {name} | {roc_auc_score(y, values):.3f} | {caught} of {(y == 0).sum()} |")
    lines += [
        "",
        f"Brier score of the logistic regression: {brier_score_loss(y, chance):.3f} "
        f"(always saying {y.mean():.0%}: {brier_score_loss(y, np.full(len(y), y.mean())):.3f}; "
        "lower is better).",
        "The last column picks its limit on these same questions, so it is a best case.",
    ]
    return "\n".join(lines)


def misrouted(model: IntentClassifier, questions: Sequence[str]) -> list[str]:
    """Ordinary rule questions that the model would send elsewhere."""
    out = []
    for q in questions:
        kind, chance = model.predict(q)
        if kind in ("compare", "history"):
            out.append(f"{q} ({kind}, {chance:.2f})")
    return out
