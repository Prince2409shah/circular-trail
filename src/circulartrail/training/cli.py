"""Prepare the data for fine-tuning.

uv run python -m circulartrail.training.cli questions     # asks Gemini, about 120 calls
uv run python -m circulartrail.training.cli export        # needs the search index
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from qdrant_client import QdrantClient

from circulartrail.config import Settings, get_settings
from circulartrail.evaluation.retrieval import Question, read_questions
from circulartrail.llm.cli import make_llm
from circulartrail.llm.client import LLMError
from circulartrail.retrieval.cli import collection_name, load_units
from circulartrail.retrieval.embed import FastEmbedder
from circulartrail.retrieval.search import Retriever
from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.storage.queries import same_rule_pairs
from circulartrail.training.pairs import make_examples, rules
from circulartrail.training.questions import (
    TrainingQuestion,
    choose,
    read,
    save,
    write_questions,
)
from circulartrail.training.topics import make_folds, paragraph, topics

DATASETS = Path("evaluation/datasets")
QUESTIONS = DATASETS / "train_questions_v1.csv"
EXPORT = Path("data/training")  # git-ignored: rebuilt from the questions and the database
EVALUATED = ("retrieval_dev_v1", "links_dev_v1")
FOLDS = 5
NEVER_HELD_OUT = -1  # topics that no evaluation question is about
TODAY = date(2026, 12, 25)  # fixed, so that the export is the same on every run
PAUSE = 6.5  # seconds between calls, to stay under a free tier's calls per minute


def _questions(settings: Settings, root: Path, limit: int | None) -> None:
    units = choose(load_units(settings, root, with_context=True))[:limit]
    llm = make_llm(settings, PAUSE)
    written: list[TrainingQuestion] = []
    for done, questions in write_questions(llm, units):
        written += questions
        print(f"{done} of {len(units)} clauses, {len(written)} questions", flush=True)
    if limit:
        for q in written:
            print(f"{q.path:>14}  {q.style:9}  {q.question}")
        print("a trial with --limit: nothing saved")
        return
    save(root / QUESTIONS, written)
    print(f"written to {QUESTIONS.as_posix()}")


def _write_lines(path: Path, rows: Iterable[Mapping[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def evaluation_questions(root: Path) -> list[Question]:
    return [q for name in EVALUATED for q in read_questions(root / DATASETS / f"{name}.csv")]


def _export(settings: Settings, root: Path) -> None:
    """Write plain files, so that training needs neither the database nor this package."""
    units = load_units(settings, root, with_context=True)
    engine = make_engine(settings)
    try:
        with make_session_factory(engine)() as session:
            same_rule = same_rule_pairs(session)
    finally:
        engine.dispose()
    topic_of = topics(units, same_rule)
    questions = evaluation_questions(root)
    folds = make_folds(questions, topic_of, FOLDS)
    fold = {
        u.id: folds.of_topic.get(topic_of[u.instrument_key, paragraph(u.path)], NEVER_HELD_OUT)
        for u in units
    }

    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    retriever = Retriever(client, collection_name(settings, True), embedder)
    examples = make_examples(
        read(root / QUESTIONS),
        units,
        rules(units, same_rule),
        lambda q, day: [h.id for h in retriever.search(q, day, limit=20)],
        TODAY,
    )
    _write_lines(
        root / EXPORT / "units.jsonl",
        (
            {
                "id": u.id,
                "fold": fold[u.id],
                "text": u.search_text,
                "valid_from": str(u.valid_from),
                "valid_to": str(u.valid_to) if u.valid_to else None,
            }
            for u in units
        ),
    )
    _write_lines(
        root / EXPORT / "examples.jsonl",
        (
            {
                "fold": fold[e.positive],
                "question": e.question,
                "rule": e.rule,
                "positive": e.positive,
                "negatives": e.negatives,
                "as_of": str(e.as_of),
                "dated_positive": e.dated_positive,
                "outdated": e.outdated,
            }
            for e in examples
        ),
    )
    _write_lines(
        root / EXPORT / "questions.jsonl",
        (
            {
                "id": q.id,
                "fold": folds.of_question[q.id],
                "question": q.question,
                "as_of": str(q.as_of),
            }
            for q in questions
        ),
    )
    print(f"{len(examples)} examples and {len(units)} clauses written to {EXPORT.as_posix()}")
    asked, taught = Counter(folds.of_question.values()), Counter(fold[e.positive] for e in examples)
    for k in range(FOLDS):
        print(f"fold {k}: test on {asked[k]}, train on {len(examples) - taught[k]} questions")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    q = sub.add_parser("questions", help="write training questions with the language model")
    q.add_argument("--limit", type=int, help="only the first N clauses; nothing is saved")
    sub.add_parser("export", help="write the training examples and the folds to data/training")
    args = ap.parse_args(argv)
    try:
        if args.command == "questions":
            _questions(get_settings(), args.root, args.limit)
        else:
            _export(get_settings(), args.root)
    except LLMError as e:
        print(f"Stopped: {e}\nSaved replies are kept: run the same command again to go on.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
