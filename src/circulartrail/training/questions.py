"""Write training questions for the search models with a language model (Phase 5.2).

Fine-tuning needs pairs of (question, clause that answers it), and nobody has asked our tool
enough real questions yet. So a model reads each clause and writes questions for it.

The questions are only for training. The evaluation questions come from elsewhere, and the
split in `topics.py` keeps their clauses out of training.
"""

import csv
import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, fields
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from circulartrail.llm.client import LLM, BadReplyError
from circulartrail.retrieval.units import SearchUnit

MIN_CHARS = 60  # shorter clauses ("Registration certificate") give no question of their own
MAX_CHARS = 1500  # of a clause's text in the prompt; Annex IV alone has 19,550
PER_CALL = 8  # clauses in one call: fewer calls, and the model sees how they differ
STYLES = ("plain", "keywords", "situation")

SYSTEM = """You write search questions for a tool about the RBI's KYC rules for NBFCs.
You get numbered clauses. For EACH clause write three questions that this clause answers:
- plain: a full question in everyday words, as an employee would ask a colleague
- keywords: 3 to 7 words typed into a search box, not a sentence
- situation: a short concrete case with a customer or company, ending in a question

Rules:
- The clause must hold the answer, and answer it better than the other clauses do.
- Use other words than the clause where a normal person would: "ID papers" for "officially
  valid document", "video call" for "V-CIP", "real owner" for "beneficial owner".
- Never mention a paragraph, a clause, a circular, the RBI's document or a date.
- Do not put the answer into the question.
- If a clause holds no rule, definition or fact (a bare heading), leave it out."""

# "as per paragraph 12" or "this clause" would never be typed by a user.
_REFERS_TO_TEXT = re.compile(r"\b(paragraph|para|clause|circular|sub-?clause|annex)\b", re.I)


class ClauseQuestions(BaseModel):
    clause: int
    plain: str
    keywords: str
    situation: str


class Batch(BaseModel):
    items: list[ClauseQuestions]


@dataclass(frozen=True)
class TrainingQuestion:
    instrument_key: str
    path: str
    valid_from: date  # with the two above: the search unit that the question was written from
    style: str
    question: str


def normal(text: str) -> str:
    """Lower case, without punctuation: for telling whether two wordings are the same."""
    return re.sub(r"\W+", " ", text.lower()).strip()


def choose(units: Sequence[SearchUnit]) -> list[SearchUnit]:
    """One unit per distinct wording: the newest one, in document order."""
    newest: dict[str, SearchUnit] = {}
    for u in units:
        if len(u.text) < MIN_CHARS:
            continue
        known = newest.get(normal(u.text))
        if known is None or u.valid_from > known.valid_from:
            newest[normal(u.text)] = u
    chosen = {u.id for u in newest.values()}
    return [u for u in units if u.id in chosen]


def prompt(batch: Sequence[SearchUnit]) -> str:
    parts = []
    for i, u in enumerate(batch, start=1):
        # The end of the text is the clause itself, the start is its parents.
        text = u.search_text if len(u.search_text) <= MAX_CHARS else u.text[:MAX_CHARS]
        parts.append(f"[{i}]\n{text}")
    return "\n\n".join(parts)


def usable(question: str) -> bool:
    return len(question.split()) >= 3 and not _REFERS_TO_TEXT.search(question)


def write_questions(
    llm: LLM, units: Sequence[SearchUnit]
) -> Iterator[tuple[int, list[TrainingQuestion]]]:
    """Yield (clauses done so far, questions) per call. A useless reply costs one batch."""
    for start in range(0, len(units), PER_CALL):
        batch = units[start : start + PER_CALL]
        done = start + len(batch)
        try:
            reply = llm.ask(SYSTEM, prompt(batch), Batch).value
        except BadReplyError as e:
            print(f"batch {start}-{done} skipped: {e}")
            yield done, []
            continue
        out = []
        seen = set()
        for item in reply.items:
            if not 1 <= item.clause <= len(batch) or item.clause in seen:
                continue  # a clause number that we did not give, or gave twice
            seen.add(item.clause)
            u = batch[item.clause - 1]
            for style in STYLES:
                text = " ".join(getattr(item, style).split())
                if usable(text):
                    out.append(
                        TrainingQuestion(u.instrument_key, u.path, u.valid_from, style, text)
                    )
        yield done, out


def save(path: Path, questions: Sequence[TrainingQuestion]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, [f.name for f in fields(TrainingQuestion)], lineterminator="\n")
        writer.writeheader()
        writer.writerows(asdict(q) for q in questions)


def read(path: Path) -> list[TrainingQuestion]:
    with path.open(encoding="utf-8", newline="") as fh:
        return [
            TrainingQuestion(
                r["instrument_key"],
                r["path"],
                date.fromisoformat(r["valid_from"]),
                r["style"],
                r["question"],
            )
            for r in csv.DictReader(fh)
        ]
