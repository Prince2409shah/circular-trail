"""What each question cost and how long each step took (Phase 7.3).

One line of JSON per question in a git-ignored file: questions can be private, so they are not
sent to a tracing service (ADR-026).
"""

import json
import threading
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from circulartrail.answering.pipeline import Answer

_LOCK = threading.Lock()


class StageTimes(BaseModel):
    stage: str
    runs: int
    p50: float  # seconds: half of the runs were faster
    p95: float


class Usage(BaseModel):
    questions: int
    refused: int
    model_calls: int  # really sent; saved replies are not counted
    cost_usd: float
    stages: list[StageTimes]


def write(path: Path, answer: Answer) -> None:
    row = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "question": answer.question,
        "as_of": str(answer.as_of),
        "status": answer.status,
        "doubts": sum(bool(c.doubt) for c in answer.claims),
        "steps": [vars(s) for s in answer.steps],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a line cut off by a crash must not break the page
    return rows


def percentile(values: Sequence[float], share: float) -> float:
    """The value that this share of the values does not exceed (nearest rank)."""
    ordered = sorted(values)
    return ordered[max(0, ceil(share * len(ordered)) - 1)]


def summarise(rows: Iterable[dict[str, Any]]) -> Usage:
    """Times are per question: a step that ran twice for one question is added up."""
    seconds: dict[str, list[float]] = defaultdict(list)
    questions = refused = calls = 0
    cost = 0.0
    for row in rows:
        questions += 1
        refused += row["status"] == "refused"
        per_stage: dict[str, float] = defaultdict(float)
        waited = False  # a saved reply reports the time of the first call, not of this one
        for s in row["steps"]:
            waited |= s["cached"]
            per_stage[s["name"]] += s["seconds"]
            calls += s["input_tokens"] > 0 and not s["cached"]
            cost += s["cost_usd"]
        if not waited and per_stage:
            for name, spent in per_stage.items():
                seconds[name].append(spent)
            seconds["total"].append(sum(per_stage.values()))
    stages = [
        StageTimes(
            stage=name,
            runs=len(v),
            p50=round(percentile(v, 0.5), 3),
            p95=round(percentile(v, 0.95), 3),
        )
        for name, v in seconds.items()
    ]
    stages.sort(key=lambda s: s.stage == "total")
    return Usage(
        questions=questions, refused=refused, model_calls=calls, cost_usd=cost, stages=stages
    )
