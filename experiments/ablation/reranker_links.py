"""E015: do the reranker (Phase 5) and the clause links (Phase 4) help? A 2x2 ablation.

    uv run python experiments/ablation/reranker_links.py search    # needs Qdrant, about 4 min
    uv run python experiments/ablation/reranker_links.py analyse   # seconds, no services

PLAN, written before `search` ran for the first time (29 December 2026)
- Setups: base (hybrid + date + context), +rerank, +links, +both (the app). Nothing is tuned.
- Honest starting point: the nDCG@10 averages of all four setups were already known from E014.
  So this is a closer look at known data, not a fresh confirmation.
- Main result: nDCG@10 on the 110 test questions. Dev (100) was used to choose the setup, so it
  can only support, not prove. The 20 link questions were written from the links and their
  labels are drafts: reported separately, never pooled.
- Six comparisons on test: reranker without/with links, links without/with reranker, both
  against base, and the interaction. A gain or loss counts as shown only if the Holm-corrected
  p-value is below 0.05 on test AND dev points the same way.
- Questions sharing a right clause are resampled together.
- New measurement: the app gives the answer model 16 sources, so "is a right clause among the
  16" (exact McNemar test) and Recall@16 matter more for answers than the order of the first 10.
- Splits by question type are for looking only.
- No setting of the app is changed on the basis of the test set.
"""

import json
import sys
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from statistics import mean

from circulartrail.config import get_settings
from circulartrail.evaluation.ablation import (
    cluster_bootstrap,
    clusters,
    holm,
    mcnemar_p,
    sign_flip_p,
)
from circulartrail.evaluation.ranking import ndcg_at_k, recall_at_k, reciprocal_rank
from circulartrail.evaluation.retrieval import Question, read_questions

SETS = ("retrieval_test_v1", "retrieval_dev_v1", "links_dev_v1")
DATASETS = Path("evaluation/datasets")
RESULTS = Path("evaluation/results")
OUT = RESULTS / "ablation_v1"
SOURCES = 16  # answering/pipeline.py: what the answer model reads
# our name -> (links, rerank, name in the scores.json of retrieval.cli eval)
SETUPS = {
    "base": (False, False, "hybrid + date"),
    "rerank": (False, True, "hybrid + date + rerank"),
    "links": (True, False, "hybrid + date + links"),
    "both": (True, True, "hybrid + date + rerank + links"),
}
# comparison -> weight of each setup in the difference
CONTRASTS: dict[str, dict[str, int]] = {
    "reranker, no links": {"rerank": 1, "base": -1},
    "reranker, with links": {"both": 1, "links": -1},
    "links, no reranker": {"links": 1, "base": -1},
    "links, with reranker": {"both": 1, "rerank": -1},
    "both against base": {"both": 1, "base": -1},
    "interaction": {"both": 1, "links": -1, "rerank": -1, "base": 1},
}
Table = dict[str, list[float]]  # setup -> one value per question


def search(names: Sequence[str] = SETS) -> None:
    from qdrant_client import QdrantClient

    from circulartrail.retrieval.embed import FastEmbedder
    from circulartrail.retrieval.rerank import FastReranker
    from circulartrail.retrieval.search import Retriever

    class Remembering:
        """`rerank` and `both` rerank the same 20 clauses, so the scores are computed once."""

        def __init__(self, inner: FastReranker) -> None:
            self.inner = inner
            self.seen: dict[tuple[str, ...], list[float]] = {}

        def scores(self, query: str, texts: Sequence[str]) -> list[float]:
            key = (query, *texts)
            if key not in self.seen:
                self.seen[key] = self.inner.scores(query, texts)
            return self.seen[key]

    class RememberingEmbedder(FastEmbedder):
        """The four setups embed the same question, so it is embedded once."""

        query = cache(FastEmbedder.query)

    cfg = get_settings()
    retriever = Retriever(
        QdrantClient(url=cfg.qdrant_url, timeout=60),
        f"{cfg.qdrant_collection_prefix}_context",
        RememberingEmbedder(cfg.embedding_model, cfg.embedding_cache_dir),
        Remembering(FastReranker(cfg.rerank_model, cfg.embedding_cache_dir)),
    )
    OUT.mkdir(parents=True, exist_ok=True)
    for name in names:
        questions = read_questions(DATASETS / f"{name}.csv")
        rows = {}
        for i, q in enumerate(questions, 1):
            rows[q.id] = {
                setup: [
                    f"{h.instrument_key}|{h.path}"
                    for h in retriever.search(
                        q.question,
                        q.as_of,
                        "hybrid",
                        SOURCES,
                        links,
                        rerank_for=q.question if rerank else None,
                    )
                ]
                for setup, (links, rerank, _) in SETUPS.items()
            }
            if i % 20 == 0 or i == len(questions):
                print(f"{name}: {i}/{len(questions)}", flush=True)
        (OUT / f"ranks_{name}.json").write_text(
            json.dumps(rows, indent=0) + "\n", encoding="utf-8", newline="\n"
        )


def relevant(q: Question) -> frozenset[str]:
    return frozenset(f"{q.instrument_key}|{p}" for p in q.relevant_paths)


def contrast(table: Mapping[str, Sequence[float]], weights: Mapping[str, int]) -> list[float]:
    n = len(table["base"])
    return [sum(w * table[s][i] for s, w in weights.items()) for i in range(n)]


def shown(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def compare(table: Table, groups: Sequence[int]) -> list[str]:
    diffs = {name: contrast(table, w) for name, w in CONTRASTS.items()}
    p = {name: sign_flip_p(d, groups) for name, d in diffs.items()}
    corrected = holm(p)
    lines = [
        "| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse "
        "| Smallest change it could see |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, d in diffs.items():
        m, low, high, se = cluster_bootstrap(d, groups)
        up, down = sum(x > 1e-9 for x in d), sum(x < -1e-9 for x in d)
        lines.append(
            f"| {name} | {m:+.3f} | {low:+.3f} to {high:+.3f} | {shown(p[name])} "
            f"| {shown(corrected[name])} | {up} / {len(d) - up - down} / {down} | {2.8 * se:.3f} |"
        )
    return lines


def yes_no(table: Table) -> list[str]:
    lines = ["| Comparison | Gained | Lost | p (McNemar) |", "|---|---|---|---|"]
    for name, w in CONTRASTS.items():
        if name == "interaction":
            continue
        d = contrast(table, w)
        up, down = sum(x > 0 for x in d), sum(x < 0 for x in d)
        lines.append(f"| {name} | {up} | {down} | {shown(mcnemar_p(up, down))} |")
    return lines


def tables(
    questions: Sequence[Question], ranks: Mapping[str, Mapping[str, list[str]]]
) -> dict[str, Table]:
    out: dict[str, Table] = {m: {} for m in ("ndcg", "mrr", "recall10", "recall16", "any16")}
    for s in SETUPS:
        pairs = [(ranks[q.id][s], set(relevant(q))) for q in questions]
        out["ndcg"][s] = [ndcg_at_k(r, rel, 10) for r, rel in pairs]
        out["mrr"][s] = [reciprocal_rank(r, rel, 10) for r, rel in pairs]
        out["recall10"][s] = [recall_at_k(r, rel, 10) for r, rel in pairs]
        out["recall16"][s] = [recall_at_k(r, rel, SOURCES) for r, rel in pairs]
        out["any16"][s] = [float(bool(rel & set(r[:SOURCES]))) for r, rel in pairs]
    return out


def reproduced(name: str, questions: Sequence[Question], ndcg: Table) -> str:
    """The same per-question nDCG@10 as in the saved run? Then the index and models are the same."""
    saved = json.loads((RESULTS / name / "scores.json").read_text(encoding="utf-8"))["scores"]
    different = 0
    for s, (_, _, long) in SETUPS.items():
        old = {row["question_id"]: row["ndcg"] for row in saved[long]}
        different += sum(abs(old[q.id] - v) > 1e-9 for q, v in zip(questions, ndcg[s], strict=True))
    total = len(SETUPS) * len(questions)
    return f"Same nDCG@10 as the saved run: {total - different} of {total} values."


def section(title: str, name: str) -> tuple[list[str], list[Question], dict[str, Table]]:
    questions = read_questions(DATASETS / f"{name}.csv")
    ranks = json.loads((OUT / f"ranks_{name}.json").read_text(encoding="utf-8"))
    t = tables(questions, ranks)
    groups = clusters([relevant(q) for q in questions])
    lines = [f"## {title}", ""]
    drafts = sum(not q.verified for q in questions)
    if drafts:
        lines += [f"DRAFT: {drafts} labels are not checked by a person. Do not quote.", ""]
    lines += [
        f"{len(questions)} questions in {len(set(groups))} independent groups. "
        + reproduced(name, questions, t["ndcg"]),
        "",
        "| Setup | nDCG@10 | MRR@10 | Recall@10 | Recall@16 | A right clause in the 16 |",
        "|---|---|---|---|---|---|",
    ]
    for s in SETUPS:
        lines.append(
            f"| {s} | "
            + " | ".join(f"{mean(t[m][s]):.3f}" for m in ("ndcg", "mrr", "recall10", "recall16"))
            + f" | {sum(t['any16'][s]):.0f} of {len(questions)} |"
        )
    lines += ["", "nDCG@10:", "", *compare(t["ndcg"], groups)]
    lines += ["", "Recall@16:", "", *compare(t["recall16"], groups)]
    lines += ["", "A right clause among the 16 sources:", "", *yes_no(t["any16"]), ""]
    return lines, questions, t


def analyse() -> None:
    lines = ["# E015: reranker x links", ""]
    kept = {}
    for title, name in zip(
        ("Test set (main result)", "Dev set (was used to choose the setup)", "Link questions"),
        SETS,
        strict=True,
    ):
        part, questions, t = section(title, name)
        lines += part
        kept[name] = (questions, t)

    both_sets = [kept[n] for n in SETS[:2]]
    questions = [q for qs, _ in both_sets for q in qs]
    groups = clusters([relevant(q) for q in questions])
    lines += ["## Test and dev together (exploratory: dev favours the chosen setup)", ""]
    lines += [f"{len(questions)} questions in {len(set(groups))} independent groups. nDCG@10:", ""]
    pooled = {s: [v for _, t in both_sets for v in t["ndcg"][s]] for s in SETUPS}
    lines += [*compare(pooled, groups), "", "## By question type (exploratory), nDCG@10", ""]
    lines += ["| Set, type | n | " + " | ".join(SETUPS) + " |", "|---|---|" + "---|" * len(SETUPS)]
    for name, (qs, t) in kept.items():
        for kind in dict.fromkeys(q.category for q in qs):
            at = [i for i, q in enumerate(qs) if q.category == kind]
            cells = [f"{mean(t['ndcg'][s][i] for i in at):.3f}" for s in SETUPS]
            lines.append(f"| {name}, {kind} | {len(at)} | " + " | ".join(cells) + " |")
    text = "\n".join(lines) + "\n"
    (OUT / "report.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    if sys.argv[1] == "search":
        search(sys.argv[2:] or SETS)  # name a question set to run only that one
    else:
        analyse()
