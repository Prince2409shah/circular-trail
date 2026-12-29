"""Commands for the retrieval phase.

uv run python -m circulartrail.retrieval.cli index
uv run python -m circulartrail.retrieval.cli search "How long are records kept?" --as-of 2024-06-01
uv run python -m circulartrail.retrieval.cli eval
uv run python -m circulartrail.retrieval.cli export     # the index as a folder, for hosting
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
from circulartrail.retrieval.client import make_client
from circulartrail.retrieval.embed import FastEmbedder
from circulartrail.retrieval.index import build_index, copy_index
from circulartrail.retrieval.rerank import FastReranker
from circulartrail.retrieval.search import CANDIDATES, LINK_SEEDS, RERANK_DEPTH, RRF_K, Retriever
from circulartrail.retrieval.units import SearchUnit, build_units
from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.storage.queries import clause_history, issue_dates, references

DATASETS = Path("evaluation/datasets")
RESULTS = Path("evaluation/results")
EXPORT = Path("data/index")  # git-ignored
# links_dev: only questions whose answer needs a clause that another clause points to. It was
# written to test link following, so it shows what links can do, not how often they matter.
QUESTION_SETS = ("retrieval_dev_v1", "links_dev_v1")
TEST_SET = "retrieval_test_v1"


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
            links = references(session)
    finally:
        engine.dispose()
    return build_units(versions, repealed, with_context, links)


def collection_name(settings: Settings, with_context: bool) -> str:
    return f"{settings.qdrant_collection_prefix}_{'context' if with_context else 'bare'}"


def _index(settings: Settings, root: Path, client: QdrantClient) -> None:
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    for with_context in (True, False):
        units = load_units(settings, root, with_context)
        name = collection_name(settings, with_context)
        print(f"indexing {len(units)} units into {name} ...", flush=True)
        print(f"   {name}: {build_index(client, name, units, embedder)} points")


def _reranker(settings: Settings) -> FastReranker:
    return FastReranker(settings.rerank_model, settings.embedding_cache_dir)


def _search(settings: Settings, client: QdrantClient, args: argparse.Namespace) -> None:
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    reranker = _reranker(settings) if args.rerank else None
    retriever = Retriever(client, collection_name(settings, True), embedder, reranker)
    question = args.query if args.rerank else None
    hits = retriever.search(
        args.query, args.as_of, args.mode, args.limit, args.links, rerank_for=question
    )
    for i, h in enumerate(hits, 1):
        until = h.valid_to or "today"
        print(f"{i:2}. {h.instrument_key} {h.path}  [{h.valid_from} to {until}]  {h.score:.4f}")
        print(f"    {' '.join(h.text.split())[:160]}")


def _eval(settings: Settings, root: Path, client: QdrantClient, name: str) -> int:
    file = root / DATASETS / f"{name}.csv"
    questions = read_questions(file)
    if name == TEST_SET and (drafts := sum(not q.verified for q in questions)):
        print(
            f"{drafts} test questions are not checked by a person yet, so the test set is locked."
        )
        return 1
    problems = unanswerable(questions, load_units(settings, root, with_context=True))
    if problems:
        print("The question file has labels that can never be found:", *problems, sep="\n  ")
        return 1
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    reranker = _reranker(settings)
    retrievers = {
        ctx: Retriever(client, collection_name(settings, ctx), embedder, reranker)
        for ctx in (True, False)
    }
    results = run_setups(questions, retrievers)
    text = report(questions, results)
    write_results(
        root / RESULTS / name,
        text,
        results,
        {
            "questions_sha256": hashlib.sha256(
                file.read_text(encoding="utf-8").encode()
            ).hexdigest(),
            "embedding_model": settings.embedding_model,
            "bm25_k1": K1,
            "bm25_b": B,
            "rrf_k": RRF_K,
            "candidates": CANDIDATES,
            "link_seeds": LINK_SEEDS,
            "rerank_model": settings.rerank_model,
            "rerank_depth": RERANK_DEPTH,
        },
    )
    print(text)
    print(f"\nwritten to {(RESULTS / name).as_posix()}/")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="rebuild the search index from PostgreSQL")
    x = sub.add_parser("export", help="copy the app's index from the server into a folder")
    x.add_argument("--to", type=Path, default=EXPORT, help="the folder, relative to the root")
    e = sub.add_parser("eval", help="rebuild the index, then measure every setup")
    e.add_argument("--set", choices=["dev", "test"], default="dev", help="test: once, at the end")
    s = sub.add_parser("search", help="search clauses in force on a date")
    s.add_argument("query")
    s.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    s.add_argument("--mode", choices=["bm25", "dense", "hybrid"], default="hybrid")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--links", action="store_true", help="follow links between clauses")
    s.add_argument("--rerank", action="store_true", help="let the reranker order the best hits")
    args = ap.parse_args(argv)

    settings = get_settings()
    client = make_client(settings)
    if args.command == "search":
        _search(settings, client, args)
        return 0
    if args.command == "export":
        folder = args.root / args.to
        target = QdrantClient(path=str(folder))
        try:
            count = copy_index(client, target, collection_name(settings, True))
        finally:
            target.close()
        print(f"{count} points copied to {folder}")
        return 0
    _index(settings, args.root, client)
    if args.command == "eval":
        names = QUESTION_SETS if args.set == "dev" else (TEST_SET,)
        return max(_eval(settings, args.root, client, name) for name in names)
    return 0


if __name__ == "__main__":
    sys.exit(main())
