"""Measure answers: right facts, right citations, right refusals, cost and speed (Phase 3.5).

No model judges the answers here. An answer counts as right if it holds every
key fact of the label and no outdated one, for example "10%" and not "25%".
"""

import csv
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from statistics import mean, median

from circulartrail.answering.numbers import normalise
from circulartrail.answering.pipeline import Answer, Pipeline
from circulartrail.evaluation.retrieval import read_questions
from circulartrail.llm.budget import list_price
from circulartrail.llm.client import LLMError, Usage


@dataclass(frozen=True)
class AnswerQuestion:
    id: str
    question: str
    as_of: date
    facts: tuple[tuple[str, ...], ...]  # each fact is a tuple of accepted wordings
    wrong_facts: tuple[str, ...]  # true on another date only
    relevant: frozenset[str]  # "instrument|path"; empty = the rules hold no answer
    verified: bool

    @property
    def answerable(self) -> bool:
        return bool(self.relevant)


@dataclass(frozen=True)
class AnswerScore:
    question_id: str
    answerable: bool
    status: str
    facts_found: float  # share of the key facts, 0 to 1
    outdated_fact: bool
    correct: bool
    citation_precision: float | None  # None = nothing was cited
    citation_recall: float | None  # None = the question has no right clause
    stale_citation: bool
    source_found: bool | None  # was a right clause among the sources shown to the model?
    dropped_claims: int
    doubted_claims: int  # shown with a warning
    llm_calls: int
    input_tokens: int
    output_tokens: int
    seconds: float


def load_set(folder: Path, name: str) -> list[AnswerQuestion]:
    """Join retrieval_<name>_v1.csv (questions, right clauses) with answer_<name>_v1.csv (facts).

    A row of the second file with its own question text is one that the rules cannot answer.
    """
    labelled = {q.id: q for q in read_questions(folder / f"retrieval_{name}_v1.csv")}
    out = []
    with (folder / f"answer_{name}_v1.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            facts = tuple(tuple(f.split("|")) for f in row["facts"].split(";") if f)
            verified = row["status"] == "verified"
            wrong = tuple(f for f in row["wrong_facts"].split(";") if f)
            if row["question"]:
                if facts or row["id"] in labelled:
                    raise ValueError(f"{row['id']}: an unanswerable question cannot have facts")
                day = date.fromisoformat(row["as_of"])
                out.append(
                    AnswerQuestion(row["id"], row["question"], day, (), (), frozenset(), verified)
                )
                continue
            q = labelled.pop(row["id"])
            if not facts:
                raise ValueError(f"{row['id']}: no key facts")
            relevant = frozenset(f"{q.instrument_key}|{p}" for p in q.relevant_paths)
            out.append(
                AnswerQuestion(
                    q.id, q.question, q.as_of, facts, wrong, relevant, verified and q.verified
                )
            )
    if labelled:
        raise ValueError(f"questions without key facts: {', '.join(sorted(labelled))}")
    return out


def unchecked(questions: Sequence[AnswerQuestion]) -> int:
    return sum(not q.verified for q in questions)


def contains(text: str, fact: str) -> bool:
    """Whole-word search after writing numbers one way: "5 years" is in "for five years"."""
    pattern = rf"(?<![\w.]){re.escape(normalise(fact))}(?!\w)"
    return re.search(pattern, normalise(text)) is not None


def score(q: AnswerQuestion, a: Answer) -> AnswerScore:
    text = " ".join(c.text for c in a.claims)
    found = [any(contains(text, wording) for wording in fact) for fact in q.facts]
    outdated = any(contains(text, w) for w in q.wrong_facts)
    cited = {f"{c.instrument_key}|{c.path}" for c in a.claims}
    llm = [s for s in a.steps if s.input_tokens]
    refused = not a.claims
    return AnswerScore(
        question_id=q.id,
        answerable=q.answerable,
        status=a.status,
        facts_found=mean(found) if found else 0.0,
        outdated_fact=outdated,
        correct=(all(found) and not outdated) if q.answerable else refused,
        citation_precision=len(cited & q.relevant) / len(cited) if cited else None,
        citation_recall=len(cited & q.relevant) / len(q.relevant) if q.answerable else None,
        stale_citation=any(
            not (c.valid_from <= q.as_of and (c.valid_to is None or q.as_of < c.valid_to))
            for c in a.claims
        ),
        source_found=any(f"{h.instrument_key}|{h.path}" in q.relevant for h in a.sources)
        if q.answerable
        else None,
        dropped_claims=len(a.dropped),
        doubted_claims=sum(bool(c.doubt) for c in a.claims),
        llm_calls=len(llm),
        input_tokens=sum(s.input_tokens for s in llm),
        output_tokens=sum(s.output_tokens for s in llm),
        seconds=round(sum(s.seconds for s in llm), 3),
    )


Result = tuple[AnswerQuestion, Answer, AnswerScore]


def run(
    pipeline: Pipeline, questions: Sequence[AnswerQuestion], progress: Callable[[str], None]
) -> tuple[list[Result], str]:
    """Answer every question. Stops at the first LLMError (quota, budget, network) and says why."""
    results: list[Result] = []
    for i, q in enumerate(questions, start=1):
        try:
            answer = pipeline.ask(q.question, today=q.as_of, as_of=q.as_of)
        except LLMError as e:
            return results, str(e)
        s = score(q, answer)
        results.append((q, answer, s))
        progress(f"{i:3}/{len(questions)} {q.id} {s.status:9} {'ok' if s.correct else 'WRONG'}")
    return results, ""


def _share(values: Sequence[float | bool | None]) -> str:
    known = [float(v) for v in values if v is not None]
    return f"{mean(known):.1%} (of {len(known)})" if known else "n/a"


def _percentile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def report(results: Sequence[Result], model: str, setup: str) -> str:
    scores = [s for _, _, s in results]
    yes = [s for s in scores if s.answerable]
    no = [s for s in scores if not s.answerable]
    answered = [s for s in scores if s.status in ("answered", "partial")]
    refused = [s for s in scores if s.status not in ("answered", "partial")]
    open_labels = unchecked([q for q, _, _ in results])
    lines = [f"Setup: {setup}. Model: {model}. Questions: {len(yes)} answerable, {len(no)} not."]
    if open_labels:
        lines.append(f"DRAFT: {open_labels} labels are not checked by a person. Do not quote.")
    price = [list_price(model, Usage(s.input_tokens, s.output_tokens)) for s in scores]
    rows = [
        ("Correct answers (all key facts, none outdated)", _share([s.correct for s in yes])),
        ("Key facts found", _share([s.facts_found for s in yes])),
        ("Answers with an outdated fact", _share([s.outdated_fact for s in yes])),
        ("Answers citing a clause not in force", _share([s.stale_citation for s in answered])),
        ("Citation precision", _share([s.citation_precision for s in yes])),
        ("Citation recall", _share([s.citation_recall for s in yes])),
        ("A right clause was among the sources", _share([s.source_found for s in yes])),
        (
            "Refusal precision (refused and unanswerable)",
            _share([not s.answerable for s in refused]),
        ),
        ("Refusal recall (unanswerable and refused)", _share([s.correct for s in no])),
        ("Claims removed by the checks", str(sum(s.dropped_claims for s in scores))),
        ("Claims shown with a doubt", str(sum(s.doubted_claims for s in scores))),
        ("LLM calls per question", f"{mean(s.llm_calls for s in scores):.2f}"),
        (
            "Tokens per question, in / out",
            f"{mean(s.input_tokens for s in scores):.0f} / "
            f"{mean(s.output_tokens for s in scores):.0f}",
        ),
        ("Price per question on the paid tier", f"${mean(price):.5f}"),
        (
            "LLM time per question, median / 95th percentile",
            f"{median(s.seconds for s in scores):.1f} s / "
            f"{_percentile([s.seconds for s in scores], 0.95):.1f} s",
        ),
    ]
    lines += ["", "| Measure | Value |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in rows]
    return "\n".join(lines)


def save(folder: Path, text: str, results: Sequence[Result]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text(text + "\n", encoding="utf-8", newline="\n")
    rows = [
        {
            **asdict(s),
            "question": q.question,
            "as_of": str(q.as_of),
            "answer": [
                {
                    "text": c.text,
                    "clause": f"{c.instrument_key} {c.path}",
                    "quote": c.quote,
                    "doubt": c.doubt,
                }
                for c in a.claims
            ],
            "note": a.note,
            "dropped": a.dropped,
        }
        for q, a, s in results
    ]
    text_rows = json.dumps(rows, ensure_ascii=False, indent=1)
    (folder / "answers.json").write_text(text_rows + "\n", encoding="utf-8", newline="\n")
