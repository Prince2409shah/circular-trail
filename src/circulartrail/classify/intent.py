"""What kind of question is this? TF-IDF + logistic regression (Phase 4.6).

    rule      what a rule says, on one day          -> search and answer
    compare   what changed between two days         -> show the differences
    history   which document changed a rule, when   -> show the amendment trail
    other     not about the KYC rules               -> search and answer (nothing is refused here)

The model is trained when it is first needed, which takes well under a second. A saved model
file would have to match the installed scikit-learn version, and loading one runs its code.
"""

import csv
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

Intent = Literal["rule", "compare", "history", "other"]
INTENTS: tuple[Intent, ...] = get_args(Intent)


@dataclass(frozen=True)
class Example:
    id: str
    question: str
    intent: Intent
    topic: str  # questions of one topic share words, so they stay in the same fold
    verified: bool


def read_examples(path: Path) -> list[Example]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    bad = [r["id"] for r in rows if r["intent"] not in INTENTS]
    if bad:
        raise ValueError(f"{path}: unknown intent in {', '.join(bad)}")
    return [
        Example(r["id"], r["question"], r["intent"], r["topic"], r["status"] == "verified")  # type: ignore[arg-type]
        for r in rows
    ]


def _prepare(question: str) -> str:
    """Every number becomes 0: that a year is named matters, which year it is does not."""
    return re.sub(r"\d+", "0", question.lower())


def make_model() -> Pipeline:
    """Word patterns ("which circular") and letter patterns (amend-ed, amend-ment)."""
    words = TfidfVectorizer(
        preprocessor=_prepare, token_pattern=r"\b\w+\b", ngram_range=(1, 2), sublinear_tf=True
    )
    letters = TfidfVectorizer(
        preprocessor=_prepare, analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True
    )
    features = FeatureUnion([("words", words), ("letters", letters)])
    # alpha=0.1 weakens the pull towards zero: with so few examples the default leaves every
    # probability near 1/4. It was set once and not tuned.
    return Pipeline(
        [
            ("features", features),
            ("classifier", LogisticRegression(alpha=0.1, class_weight="balanced", max_iter=1000)),
        ]
    )


class IntentClassifier:
    def __init__(self, examples: Sequence[Example]) -> None:
        self._model = make_model()
        self._model.fit([e.question for e in examples], [e.intent for e in examples])

    def predict(self, question: str) -> tuple[Intent, float]:
        """The intent and its probability."""
        chances = self._model.predict_proba([question])[0]
        best = int(chances.argmax())
        return str(self._model.classes_[best]), float(chances[best])  # type: ignore[return-value]


_COMPARE = re.compile(
    r"\b(?:compare[ds]?|chang(?:e[ds]?|ing)|differen(?:t|ce|ces|tly)|differs?|versus|vs"
    r"|before and after|what is new)\b",
    re.IGNORECASE,
)
_HISTORY = re.compile(
    r"\b(?:circulars?|notifications?|amend(?:ed|ments?)|introduced|inserted|repealed|deleted)\b",
    re.IGNORECASE,
)


def by_keywords(question: str) -> Intent:
    """The hand-written rule that the model has to beat. It cannot recognise "other"."""
    if _HISTORY.search(question):
        return "history"
    return "compare" if _COMPARE.search(question) else "rule"
