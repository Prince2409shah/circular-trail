"""Commands for the retrieval phase.

uv run python -m circulartrail.retrieval.cli index
uv run python -m circulartrail.retrieval.cli search "How long are records kept?" --as-of 2024-06-01
uv run python -m circulartrail.retrieval.cli eval
"""

import argparse
import hashlib
import sys
from datetime import date
from pathlib import Path

from qdrant_client import QdrantClient

from circulartrail.config import Settings, get_settings
from circulartrail.evaluation.retrieval import (
    read_questions,
    report,
    run_setups,
    unanswerable,
    write_results,
)
from circulartrail.ingestion.corpus import CorpusEntry, read_corpus
from circulartrail.retrieval.bm25 import K1, B
from circulartrail.retrieval.embed import FastEmbedder
from circulartrail.retrieval.index import build_index
from circulartrail.retrieval.search import CANDIDATES, RRF_K, Retriever
from circulartrail.retrieval.units import SearchUnit, build_units
from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.storage.queries import clause_history, issue_dates

QUESTIONS = Path("evaluation/datasets/retrieval_dev_v1.csv")
RESULTS = Path("evaluation/results/retrieval_dev_v1")


def repeal_dates(
    entries: dict[str, CorpusEntry], issued: dict[str, date | None]
) -> dict[str, date]:
    """The day each instrument was replaced, from the `replaces` column of documents.csv."""
    out = {}
    for e in entries.values():
        issued_on = issued.get(e.instrument_key)
        if e.replaces and issued_on:
            out[e.replaces] = issued_on
    return out


def load_units(settings: Settings, root: Path, with_context: bool) -> list[SearchUnit]:
    engine = make_engine(settings)
    try:
        with make_session_factory(engine)() as session:
            versions = clause_history(session)
            repealed = repeal_dates(read_corpus(root), issue_dates(session))
    finally:
        engine.dispose()
    return build_units(versions, repealed, with_context)


def collection_name(settings: Settings, with_context: bool) -> str:
    return f"{settings.qdrant_collection_prefix}_{'context' if with_context else 'bare'}"


def _index(settings: Settings, root: Path, client: QdrantClient) -> None:
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    for with_context in (True, False):
        units = load_units(settings, root, with_context)
        name = collection_name(settings, with_context)
        print(f"indexing {len(units)} units into {name} ...", flush=True)
        print(f"   {name}: {build_index(client, name, units, embedder)} points")


def _search(settings: Settings, client: QdrantClient, args: argparse.Namespace) -> None:
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    retriever = Retriever(client, collection_name(settings, True), embedder)
    for i, h in enumerate(retriever.search(args.query, args.as_of, args.mode, args.limit), 1):
        until = h.valid_to or "today"
        print(f"{i:2}. {h.instrument_key} {h.path}  [{h.valid_from} to {until}]  {h.score:.4f}")
        print(f"    {' '.join(h.text.split())[:160]}")


def _eval(settings: Settings, root: Path, client: QdrantClient) -> int:
    questions = read_questions(root / QUESTIONS)
    problems = unanswerable(questions, load_units(settings, root, with_context=True))
    if problems:
        print("The question file has labels that can never be found:", *problems, sep="\n  ")
        return 1
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    retrievers = {
        ctx: Retriever(client, collection_name(settings, ctx), embedder) for ctx in (True, False)
    }
    results = run_setups(questions, retrievers)
    text = report(questions, results)
    write_results(
        root / RESULTS,
        text,
        results,
        {
            "questions_sha256": hashlib.sha256(
                (root / QUESTIONS).read_text(encoding="utf-8").encode()
            ).hexdigest(),
            "embedding_model": settings.embedding_model,
            "bm25_k1": K1,
            "bm25_b": B,
            "rrf_k": RRF_K,
            "candidates": CANDIDATES,
        },
    )
    print(text)
    print(f"\nwritten to {RESULTS.as_posix()}/")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="rebuild the search index from PostgreSQL")
    sub.add_parser("eval", help="rebuild the index, then measure every setup")
    s = sub.add_parser("search", help="search clauses in force on a date")
    s.add_argument("query")
    s.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    s.add_argument("--mode", choices=["bm25", "dense", "hybrid"], default="hybrid")
    s.add_argument("--limit", type=int, default=5)
    args = ap.parse_args(argv)

    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    if args.command == "search":
        _search(settings, client, args)
        return 0
    _index(settings, args.root, client)
    return _eval(settings, args.root, client) if args.command == "eval" else 0


if __name__ == "__main__":
    sys.exit(main())
