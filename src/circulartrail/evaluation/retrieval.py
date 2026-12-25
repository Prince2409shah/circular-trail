"""Run the retrieval question set against several search setups (Phase 2.6-2.7)."""

import csv
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from statistics import mean

from circulartrail.evaluation.ranking import (
    ndcg_at_k,
    paired_bootstrap,
    recall_at_k,
    reciprocal_rank,
)
from circulartrail.retrieval.search import Hit, Mode, Retriever
from circulartrail.retrieval.units import SearchUnit

K = 10
CATEGORIES = ("current", "historical", "changed")


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    as_of: date
    instrument_key: str
    relevant_paths: frozenset[str]
    category: str
    verified: bool


@dataclass(frozen=True)
class Setup:
    """One search configuration to measure."""

    name: str
    mode: Mode
    date_filter: bool
    context: bool = True
    links: bool = False
    rerank: bool = False


SETUPS = (
    Setup("bm25", "bm25", date_filter=False),
    Setup("dense", "dense", date_filter=False),
    Setup("hybrid", "hybrid", date_filter=False),
    Setup("bm25 + date", "bm25", date_filter=True),
    Setup("dense + date", "dense", date_filter=True),
    Setup("hybrid + date", "hybrid", date_filter=True),
    Setup("hybrid + date + links", "hybrid", date_filter=True, links=True),
    Setup("hybrid + date + rerank", "hybrid", date_filter=True, rerank=True),
    Setup("hybrid + date + rerank + links", "hybrid", date_filter=True, links=True, rerank=True),
    Setup("bm25 + date, no context", "bm25", date_filter=True, context=False),
    Setup("dense + date, no context", "dense", date_filter=True, context=False),
    Setup("hybrid + date, no context", "hybrid", date_filter=True, context=False),
)
# (question answered, setup A, setup B): is B better than A?
COMPARISONS = (
    ("date filter", "hybrid", "hybrid + date"),
    ("hybrid vs BM25", "bm25 + date", "hybrid + date"),
    ("hybrid vs dense", "dense + date", "hybrid + date"),
    ("parents' context", "hybrid + date, no context", "hybrid + date"),
    ("links between clauses", "hybrid + date", "hybrid + date + links"),
    ("reranker", "hybrid + date", "hybrid + date + rerank"),
    ("reranker, with links", "hybrid + date + links", "hybrid + date + rerank + links"),
)


@dataclass(frozen=True)
class Score:
    question_id: str
    category: str
    recall: float
    mrr: float
    ndcg: float
    stale_rate: float  # share of the results that were not in force on the question's date
    stale_top1: float  # 1.0 if the very first result was not in force


def read_questions(path: Path) -> list[Question]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    questions = []
    for row in rows:
        if row["category"] not in CATEGORIES or row["status"] not in ("draft", "verified"):
            raise ValueError(f"{row['id']}: bad category or status")
        questions.append(
            Question(
                id=row["id"],
                question=row["question"].strip(),
                as_of=date.fromisoformat(row["as_of"]),
                instrument_key=row["instrument_key"],
                relevant_paths=frozenset(row["relevant_paths"].split("|")),
                category=row["category"],
                verified=row["status"] == "verified",
            )
        )
    if len({q.id for q in questions}) != len(questions):
        raise ValueError(f"{path}: duplicate question ids")
    return questions


def unanswerable(questions: Sequence[Question], units: Sequence[SearchUnit]) -> list[str]:
    """Labels that point at a clause with no wording in force on the question's date.

    Such a label can never be found, so it would lower every score for the wrong reason.
    """
    by_clause: dict[tuple[str, str], list[SearchUnit]] = {}
    for u in units:
        by_clause.setdefault((u.instrument_key, u.path), []).append(u)
    return [
        f"{q.id}: {q.instrument_key} {path} is not in force on {q.as_of}"
        for q in questions
        for path in sorted(q.relevant_paths)
        if not any(u.in_force_on(q.as_of) for u in by_clause.get((q.instrument_key, path), []))
    ]


def score_hits(q: Question, hits: Sequence[Hit]) -> Score:
    # The right clause in an outdated wording is a wrong answer, so it gets its own key.
    ranked = [
        f"{h.instrument_key}|{h.path}" if h.in_force_on(q.as_of) else f"stale|{h.id}" for h in hits
    ]
    relevant = {f"{q.instrument_key}|{p}" for p in q.relevant_paths}
    stale = [not h.in_force_on(q.as_of) for h in hits]
    return Score(
        question_id=q.id,
        category=q.category,
        recall=recall_at_k(ranked, relevant, K),
        mrr=reciprocal_rank(ranked, relevant, K),
        ndcg=ndcg_at_k(ranked, relevant, K),
        stale_rate=mean(stale) if stale else 0.0,
        stale_top1=float(stale[0]) if stale else 0.0,
    )


def run_setups(
    questions: Sequence[Question], retrievers: Mapping[bool, Retriever]
) -> dict[str, list[Score]]:
    """`retrievers` maps with_context (True/False) to a retriever on that index."""
    return {
        s.name: [
            score_hits(
                q,
                retrievers[s.context].search(
                    q.question,
                    q.as_of if s.date_filter else None,
                    s.mode,
                    K,
                    s.links,
                    rerank_for=q.question if s.rerank else None,
                ),
            )
            for q in questions
        ]
        for s in SETUPS
    }


def report(questions: Sequence[Question], results: Mapping[str, Sequence[Score]]) -> str:
    verified = sum(q.verified for q in questions)
    lines = [f"Questions: {len(questions)}, checked by a person: {verified}."]
    if verified < len(questions):
        lines.append("DRAFT labels: do not quote these numbers until every question is checked.")
    lines += [
        "",
        f"| Setup | Recall@{K} | MRR@{K} | nDCG@{K} | Not in force, top {K} | Not in force, 1st |",
        "|---|---|---|---|---|---|",
    ]
    for name, scores in results.items():
        lines.append(
            f"| {name} | {mean(s.recall for s in scores):.3f} | {mean(s.mrr for s in scores):.3f} "
            f"| {mean(s.ndcg for s in scores):.3f} | {mean(s.stale_rate for s in scores):.1%} "
            f"| {mean(s.stale_top1 for s in scores):.1%} |"
        )
    lines += ["", f"| Comparison | Change in nDCG@{K} | 95% interval |", "|---|---|---|"]
    for label, a, b in COMPARISONS:
        d, low, high = paired_bootstrap([s.ndcg for s in results[a]], [s.ndcg for s in results[b]])
        verdict = "" if low > 0 or high < 0 else " (not clear)"
        lines.append(f"| {label}: {a} → {b} | {d:+.3f}{verdict} | {low:+.3f} to {high:+.3f} |")
    lines += ["", f"| nDCG@{K} by question type | " + " | ".join(CATEGORIES) + " |"]
    lines.append("|---" * (len(CATEGORIES) + 1) + "|")
    for name, scores in results.items():
        cells = []
        for c in CATEGORIES:
            values = [s.ndcg for s in scores if s.category == c]
            cells.append(f"{mean(values):.3f}" if values else "-")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def write_results(
    out_dir: Path,
    text: str,
    results: Mapping[str, Sequence[Score]],
    settings: Mapping[str, object],
) -> None:
    """report.md for people, scores.json (every question, every setup) for later comparison."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(text + "\n", encoding="utf-8", newline="\n")
    data = {
        "settings": dict(settings),
        "scores": {k: [asdict(s) for s in v] for k, v in results.items()},
    }
    (out_dir / "scores.json").write_text(
        json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
