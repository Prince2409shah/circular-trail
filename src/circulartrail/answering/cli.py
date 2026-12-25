"""Ask a question, or measure the whole pipeline.

uv run python -m circulartrail.answering.cli ask "How long are records kept?" --as-of 2024-06-01
uv run python -m circulartrail.answering.cli eval              # the full pipeline
uv run python -m circulartrail.answering.cli eval --setup no-date   # an ordinary RAG system
"""

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from qdrant_client import QdrantClient

from circulartrail.answering.pipeline import Answer, Links, Options, Pipeline
from circulartrail.classify.intent import IntentClassifier, read_examples
from circulartrail.config import Settings, get_settings
from circulartrail.evaluation.answers import load_set, report, run, save, unchecked
from circulartrail.graph import compare, trail
from circulartrail.llm.cli import make_llm
from circulartrail.llm.client import LLMError
from circulartrail.retrieval.cli import collection_name
from circulartrail.retrieval.embed import FastEmbedder
from circulartrail.retrieval.rerank import FastReranker
from circulartrail.retrieval.search import Retriever
from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.verify.entailment import OnnxEntailment
from circulartrail.verify.verifier import LocalVerifier

SETUPS = {
    "full": Options(),
    "no-date": Options(date_filter=False),
    "no-terms": Options(expand=False),
    "no-links": Options(follow_links=False),
    "no-rerank": Options(rerank=False),
    "no-verify": Options(verify=False),
}
DATASETS = Path("evaluation/datasets")
INTENT_EXAMPLES = DATASETS / "intent_dev_v1.csv"
RESULTS = Path("evaluation/results")
LOG = Path("data/query_log.jsonl")  # git-ignored: questions can be private
EVAL_PAUSE = 6.5  # seconds between calls, to stay under a free tier's calls per minute


def make_pipeline(settings: Settings, root: Path, options: Options, pause: float = 0.0) -> Pipeline:
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    reranker = FastReranker(settings.rerank_model, settings.embedding_cache_dir)
    retriever = Retriever(client, collection_name(settings, True), embedder, reranker)
    links = Links(
        trail.TrailReader(make_session_factory(make_engine(settings))),
        IntentClassifier(read_examples(root / INTENT_EXAMPLES)),
    )
    verifier = None
    if options.verify:
        model = OnnxEntailment(settings.entailment_model, settings.embedding_cache_dir)
        verifier = LocalVerifier(model)
    return Pipeline(make_llm(settings, pause), retriever, options, links, verifier)


def show(a: Answer) -> str:
    lines = [f"[{a.status}] {a.date_note}"]
    for c in a.claims:
        until = c.valid_to or "today"
        lines += [
            f"- {c.text}",
            f"    {c.instrument_key} {c.path}, in force {c.valid_from} to {until}",
            f'    "{c.quote}"',
        ]
        if c.doubt:
            lines.append(f"    Please check this one: {c.doubt}")
        lines += [
            f"    {_changes(t)}"
            for t in a.trails
            if (t.instrument_key, t.path) == (c.instrument_key, c.path) and t.changes
        ]
    lines += [compare.describe(c) for c in a.comparisons]
    if a.status == "traced":
        lines += [trail.describe(t) for t in a.trails]
    if a.note:
        lines.append(f"Note: {a.note}")
    lines += [f"Removed by the checks: {d}" for d in a.dropped]
    tokens = sum(s.input_tokens + s.output_tokens for s in a.steps)
    lines.append(
        f"({sum(s.seconds for s in a.steps):.1f} s, {tokens} tokens, "
        f"${sum(s.cost_usd for s in a.steps):.4f})"
    )
    return "\n".join(lines)


def _changes(t: trail.ClauseTrail) -> str:
    last, later = t.last_change, t.later_changes
    said = [f"last {last.kind} {last.effective_on} by {last.source_title}"] if last else []
    if later:
        said.append(f"changed again {later[0].effective_on} by {later[0].source_title}")
    return "; ".join(said)


def log(a: Answer, path: Path) -> None:
    """One line per question: what it cost and how long each step took."""
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "question": a.question,
        "as_of": str(a.as_of),
        "status": a.status,
        "steps": [vars(s) for s in a.steps],
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _ask(settings: Settings, args: argparse.Namespace) -> int:
    answer = make_pipeline(settings, args.root, Options()).ask(
        args.question, date.today(), args.as_of
    )
    log(answer, args.root / LOG)
    print(show(answer))
    return 0


def _eval(settings: Settings, args: argparse.Namespace) -> int:
    questions = load_set(args.root / DATASETS, args.set)
    if args.set == "test" and (open_labels := unchecked(questions)):
        print(
            f"{open_labels} test questions are not checked by a person yet. The test set is run "
            "only once, at the end, so its labels must be right first."
        )
        return 1
    if args.limit:
        questions = questions[: args.limit]
    pipeline = make_pipeline(settings, args.root, SETUPS[args.setup], EVAL_PAUSE)
    results, stopped = run(pipeline, questions, progress=print)
    if stopped:
        print(f"\nStopped after {len(results)} of {len(questions)} questions: {stopped}")
        print("Saved replies are kept. Run the same command again later to continue.")
        return 2
    text = report(results, settings.llm_model, args.setup)
    print("\n" + text)
    if not args.limit:
        folder = args.root / RESULTS / f"answer_{args.set}_v1" / args.setup
        save(folder, text, results)
        print(f"\nwritten to {folder}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    a = sub.add_parser("ask", help="answer one question with citations")
    a.add_argument("question")
    a.add_argument("--as-of", type=date.fromisoformat, help="otherwise read from the question")
    e = sub.add_parser("eval", help="measure the pipeline on a question set")
    e.add_argument("--set", choices=["dev", "test"], default="dev")
    e.add_argument("--setup", choices=list(SETUPS), default="full")
    e.add_argument("--limit", type=int, help="only the first N questions; nothing is saved")
    args = ap.parse_args(argv)

    settings = get_settings()
    try:
        return _ask(settings, args) if args.command == "ask" else _eval(settings, args)
    except LLMError as e:
        print(f"The language model is not available: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
