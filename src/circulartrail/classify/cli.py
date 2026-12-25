"""Measure the classifiers, or classify one question.

uv run python -m circulartrail.classify.cli intent "Which circular added video KYC?"
uv run python -m circulartrail.classify.cli eval-intent           # add --llm to ask Gemini too
uv run python -m circulartrail.classify.cli eval-answerable       # needs the search index
"""

import argparse
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from qdrant_client import QdrantClient

from circulartrail.classify.answerable import read_signals, row
from circulartrail.classify.intent import IntentClassifier, by_keywords, read_examples
from circulartrail.config import Settings, get_settings
from circulartrail.evaluation.answers import load_set
from circulartrail.evaluation.classifiers import (
    Result,
    answerable_report,
    cross_validate,
    intent_report,
    misrouted,
    timed,
)
from circulartrail.llm.cli import make_llm
from circulartrail.llm.client import LLMError
from circulartrail.retrieval.cli import collection_name
from circulartrail.retrieval.embed import FastEmbedder
from circulartrail.retrieval.search import Retriever

DATASETS = Path("evaluation/datasets")
EXAMPLES = DATASETS / "intent_dev_v1.csv"
RESULTS = Path("evaluation/results/classifiers_v1")
PAUSE = 6.5  # seconds between calls, to stay under a free tier's calls per minute

SYSTEM = """You sort questions sent to a tool about the RBI's KYC rules for NBFCs. Kinds:
- rule: asks what a KYC or anti-money-laundering rule says, today or on one past day
- compare: asks what is different between two points in time
- history: asks which circular or amendment changed a rule, or when it was changed
- other: anything that is not about these KYC rules"""


class Sorted(BaseModel):
    kind: Literal["rule", "compare", "history", "other"]


def _ask_llm(settings: Settings, questions: list[str]) -> Result:
    llm = make_llm(settings, PAUSE)
    predicted: list[str] = []
    seconds = []
    for q in questions:
        reply = llm.ask(SYSTEM, f"Question: {q}", Sorted)
        predicted.append(reply.value.kind)
        seconds.append(reply.seconds)  # without our own pause
        if len(predicted) % 20 == 0:
            print(f"{len(predicted)} of {len(questions)}", flush=True)
    return Result(settings.llm_model, predicted, seconds)


def _save(root: Path, name: str, text: str) -> None:
    folder = root / RESULTS
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"{text}\n\nwritten to {(RESULTS / name).as_posix()}")


def _eval_intent(settings: Settings, root: Path, ask_llm: bool) -> None:
    examples = read_examples(root / EXAMPLES)
    questions = [e.question for e in examples]
    results = [
        timed('always "rule"', lambda _: "rule", questions),
        timed("keyword rules", by_keywords, questions),
        cross_validate(examples),
    ]
    if ask_llm:
        results.append(_ask_llm(settings, questions))
    rules = [q.question for q in load_set(root / DATASETS, "dev")]
    wrong = misrouted(IntentClassifier(examples), rules)
    text = intent_report(examples, results)
    text += f"\n\nOf the {len(rules)} questions of answer_dev_v1, all of kind rule or other, "
    text += f"{len(wrong)} are taken for compare or history:"
    _save(root, "intent.md", "\n".join([text, *(f"- {w}" for w in wrong)]))


def _eval_answerable(settings: Settings, root: Path) -> None:
    embedder = FastEmbedder(settings.embedding_model, settings.embedding_cache_dir)
    client = QdrantClient(url=settings.qdrant_url, timeout=60)
    retriever = Retriever(client, collection_name(settings, True), embedder)
    questions = load_set(root / DATASETS, "dev")
    rows = [row(read_signals(retriever, q.question, q.as_of)) for q in questions]
    _save(root, "answerable.md", answerable_report(rows, [q.answerable for q in questions]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    one = sub.add_parser("intent", help="classify one question")
    one.add_argument("question")
    ev = sub.add_parser("eval-intent", help="compare the intent methods")
    ev.add_argument("--llm", action="store_true", help="also ask the language model")
    sub.add_parser("eval-answerable", help="can the search results tell that there is no answer?")
    args = ap.parse_args(argv)

    settings = get_settings()
    try:
        if args.command == "intent":
            kind, chance = IntentClassifier(read_examples(args.root / EXAMPLES)).predict(
                args.question
            )
            print(f"{kind} ({chance:.0%})")
        elif args.command == "eval-intent":
            _eval_intent(settings, args.root, args.llm)
        else:
            _eval_answerable(settings, args.root)
    except LLMError as e:
        print(f"The language model is not available: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
