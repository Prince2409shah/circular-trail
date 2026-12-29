"""Compare ready-made and fine-tuned search models on held-out topics (E013).

    uv run python experiments/fine_tuning/evaluate.py scores.npz

Reads the file that score.py wrote, so no model runs here. Search itself is the application's
own code, on its own Qdrant collections (ct_ft_*); the index of the application is not touched.
Needs PostgreSQL and Qdrant. Every number of a tuned model comes from the model that never saw
the topic of the question.
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from statistics import mean

import numpy as np
from qdrant_client import QdrantClient

from circulartrail.config import get_settings
from circulartrail.evaluation.ranking import paired_bootstrap
from circulartrail.evaluation.retrieval import K, Question, Score, score_hits
from circulartrail.retrieval.cli import load_units
from circulartrail.retrieval.index import build_index
from circulartrail.retrieval.search import RERANK_DEPTH, Hit, Retriever
from circulartrail.training.cli import FOLDS, evaluation_questions

RESULTS = Path("evaluation/results/fine_tuning_v1")
SETS = {"D": "100 general questions", "L": "20 link questions"}
# (label, setup A, setup B): is B better than A?
COMPARISONS = (
    ("ready-made reranker", "search", "search, reranked"),
    ("tuned embeddings alone", "dense", "dense tuned"),
    ("tuned embeddings in search", "search", "search tuned"),
    ("tuned reranker against none", "search", "search, tuned reranker"),
    ("tuned reranker against ready-made", "search, reranked", "search, tuned reranker"),
    ("both tuned against ready-made reranker", "search, reranked", "both tuned"),
    ("dates in the text, ready-made", "no date filter", "no date filter, reads dates"),
    ("dates in the text, tuned", "no date filter", "no date filter, tuned to dates"),
    ("tuned to dates against date filter", "search", "no date filter, tuned to dates"),
)


class Saved:
    """Plays the embedding model: looks vectors up instead of computing them."""

    def __init__(
        self, texts: Sequence[str], units: np.ndarray, asked: Sequence[str], queries: np.ndarray
    ) -> None:
        self._units = dict(zip(texts, units.astype(float).tolist(), strict=True))
        self._queries = dict(zip(asked, queries.astype(float).tolist(), strict=True))
        self.dim = units.shape[1]

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._units[t] for t in texts]

    def query(self, text: str) -> list[float]:
        return self._queries[text]


class SavedScores:
    """Plays the reranker: looks its scores up instead of computing them."""

    def __init__(self, texts: Sequence[str], asked: Sequence[str], scores: np.ndarray) -> None:
        self._row = {q: i for i, q in enumerate(asked)}
        self._column = {t: i for i, t in enumerate(texts)}
        self._scores = scores

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        line = self._scores[self._row[query]]
        return [float(line[self._column[t]]) for t in texts]


def reorder(hits: Sequence[Hit], scores: Sequence[float]) -> list[Hit]:
    return [h for _, h in sorted(zip(scores, hits, strict=True), key=lambda p: (-p[0], p[1].id))]


def report(results: dict[str, list[Score]]) -> str:
    lines = ["Labels: 100 general questions checked by a person; the 20 link questions are DRAFTS."]
    for letter, name in SETS.items():
        lines += [
            "",
            f"### {name}",
            "",
            f"| Setup | Recall@{K} | MRR@{K} | nDCG@{K} | Not in force, 1st |",
            "|---|---|---|---|---|",
        ]
        for setup, scores in results.items():
            s = [x for x in scores if x.question_id.startswith(letter)]
            lines.append(
                f"| {setup} | {mean(x.recall for x in s):.3f} | {mean(x.mrr for x in s):.3f} "
                f"| {mean(x.ndcg for x in s):.3f} | {mean(x.stale_top1 for x in s):.0%} |"
            )
        lines += ["", f"| Comparison | Change in nDCG@{K} | 95% interval |", "|---|---|---|"]
        for label, a, b in COMPARISONS:
            before, after = (
                [x.ndcg for x in results[n] if x.question_id.startswith(letter)] for n in (a, b)
            )
            d, low, high = paired_bootstrap(before, after)
            verdict = "" if low > 0 or high < 0 else " (not clear)"
            lines.append(f"| {label} | {d:+.3f}{verdict} | {low:+.3f} to {high:+.3f} |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("scores", type=Path)
    ap.add_argument("--root", type=Path, default=Path.cwd())
    ap.add_argument("--out", type=Path, default=RESULTS)
    args = ap.parse_args()

    data = np.load(args.scores)
    settings = get_settings()
    units = {u.id: u for u in load_units(settings, args.root, with_context=True)}
    ids = data["units"].tolist()
    if set(ids) != set(units):
        raise SystemExit("the scores belong to another version of the clauses: export again")
    questions = evaluation_questions(args.root)
    if data["questions"].tolist() != [q.id for q in questions]:
        raise SystemExit("the scores belong to other questions: export again")
    column = {u: i for i, u in enumerate(ids)}
    row = {q.id: i for i, q in enumerate(questions)}
    fold_of = dict(zip(row, data["folds"].tolist(), strict=True))
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    asked = [q.question for q in questions]

    # Two versions can have the same words, but then the models give them the same numbers.
    texts = [units[i].search_text for i in ids]

    def retriever(name: str, vectors: np.ndarray, queries: np.ndarray, scores: str) -> Retriever:
        saved = Saved(texts, vectors, asked, queries)
        if name not in built:
            build_index(client, f"ct_ft_{name}", list(units.values()), saved)
            built.add(name)
        return Retriever(client, f"ct_ft_{name}", saved, SavedScores(texts, asked, data[scores]))

    def by(name: str, q: Question, hits: Sequence[Hit]) -> list[Hit]:
        line = data[name][row[q.id]]
        return reorder(hits, [float(line[column[h.id]]) for h in hits])

    built: set[str] = set()
    base = retriever("base", data["base_units"], data["base_queries"], "base_cross")
    base_tuned = retriever("base", data["base_units"], data["base_queries"], "tuned_cross")
    results: dict[str, list[Score]] = {}
    for fold in range(FOLDS):
        vectors = data[f"tuned_units_{fold}"]
        tuned = retriever(f"tuned_{fold}", vectors, data["tuned_queries"], "tuned_cross")
        for q in questions:
            if fold_of[q.id] != fold:
                continue
            day, text = q.as_of, q.question
            free = base.search(text, None, "hybrid", RERANK_DEPTH)
            setups = {
                "dense": base.search(text, day, "dense", K),
                "dense tuned": tuned.search(text, day, "dense", K),
                "search": base.search(text, day, "hybrid", K, True),
                "search tuned": tuned.search(text, day, "hybrid", K, True),
                "search, reranked": base.search(text, day, "hybrid", K, True, text),
                "search, tuned reranker": base_tuned.search(text, day, "hybrid", K, True, text),
                "both tuned": tuned.search(text, day, "hybrid", K, True, text),
                "no date filter": free,
                "no date filter, reads dates": by("base_dated", q, free),
                "no date filter, tuned to dates": by("tuned_dated", q, free),
            }
            for name, hits in setups.items():
                results.setdefault(name, []).append(score_hits(q, hits[:K]))
        print(f"fold {fold} done", flush=True)

    text = report(results)
    print(text)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.md").write_text(text + "\n", encoding="utf-8", newline="\n")
    rows = {k: [asdict(s) for s in v] for k, v in results.items()}
    (args.out / "scores.json").write_text(
        json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
