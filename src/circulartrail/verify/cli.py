"""Measure the ways to check whether a clause supports a claim (Phase 6).

uv run python -m circulartrail.verify.cli eval     # local models, free, about 30 minutes
uv run python -m circulartrail.verify.cli judge    # Gemini, about 30 calls
uv run python -m circulartrail.verify.cli report   # both, from the saved scores
"""

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from random import Random
from statistics import median
from typing import Any

from circulartrail.answering.checks import problem
from circulartrail.answering.numbers import normalise
from circulartrail.answering.prompts import Claim
from circulartrail.config import Settings, get_settings
from circulartrail.evaluation.claims import (
    Counts,
    LabelledClaim,
    auc_interval,
    count,
    cross_validate,
    kappa,
    precision_at,
    read_claims,
)
from circulartrail.llm.cli import make_llm
from circulartrail.llm.client import BadReplyError, LLMError
from circulartrail.retrieval.cli import load_units
from circulartrail.retrieval.search import Hit
from circulartrail.retrieval.units import SearchUnit
from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.storage.queries import same_rule_pairs
from circulartrail.training.topics import paragraph, topics
from circulartrail.verify import judge
from circulartrail.verify.entailment import OnnxEntailment
from circulartrail.verify.verifier import LIMIT

CLAIMS = Path("evaluation/datasets/claims_dev_v1.csv")
RESULTS = Path("evaluation/results/claims_v1")
MODELS = {
    "NLI xsmall": "Xenova/nli-deberta-v3-xsmall",
    "NLI small": "Xenova/nli-deberta-v3-small",
    "NLI base": "Xenova/DeBERTa-v3-base-mnli-fever-anli",
}
IN_APP = "NLI xsmall, clause, contradiction"  # what LocalVerifier does
PAUSE = 6.5  # seconds between calls, to stay under a free tier's calls per minute
REAL_SHARE_WRONG = (0.02, 0.10, 0.30)


def find_units(
    claims: Sequence[LabelledClaim], units: Sequence[SearchUnit]
) -> dict[str, SearchUnit]:
    """The wording each claim is about."""
    out = {}
    for c in claims:
        here = (
            u
            for u in units
            if (u.instrument_key, u.path) == (c.instrument_key, c.path) and u.in_force_on(c.as_of)
        )
        unit = next(here, None)
        if unit is None:
            raise ValueError(f"{c.id}: {c.path} has no wording on {c.as_of}")
        out[c.id] = unit
    return out


def rule_flags(claims: Sequence[LabelledClaim], unit: dict[str, SearchUnit]) -> list[bool]:
    """What the checks of Phase 3 say, which need no model."""
    flags = []
    for c in claims:
        u = unit[c.id]
        source = Hit(
            id=u.id,
            instrument_key=u.instrument_key,
            path=u.path,
            text=u.text,
            context=u.search_text,
            valid_from=u.valid_from,
            valid_to=u.valid_to,
            score=0.0,
        )
        claim = Claim(text=c.claim, source="S1", quote=c.quote)
        flags.append(problem(claim, [source], "", c.as_of) is not None)
    return flags


def missing_words(text: str, claim: str) -> float:
    """The simplest checker: the share of the claim's words that the text does not have."""
    words = normalise(claim).split()
    return sum(w not in normalise(text).split() for w in words) / len(words)


def spread(claims: Sequence[LabelledClaim]) -> list[list[LabelledClaim]]:
    """Batches for the judge without two claims on one clause: it could compare them."""
    order = list(claims)
    Random(0).shuffle(order)
    batches: list[list[LabelledClaim]] = []
    for c in order:
        for b in batches:
            if len(b) < judge.PER_CALL and all(x.path != c.path for x in b):
                b.append(c)
                break
        else:
            batches.append([c])
    return batches


def _judge(
    settings: Settings, claims: Sequence[LabelledClaim], unit: dict[str, SearchUnit]
) -> dict[str, dict[str, str]]:
    llm = make_llm(settings, PAUSE)
    out: dict[str, dict[str, str]] = {}
    batches = spread(claims)
    for n, batch in enumerate(batches, start=1):
        try:
            verdicts, _ = judge.judge(llm, [(unit[c.id].search_text, c.claim) for c in batch])
        except BadReplyError as e:
            print(f"batch {n} skipped: {e}")
            continue
        for c, v in zip(batch, verdicts, strict=True):
            if v:
                out[c.id] = {"verdict": v.verdict, "reason": v.reason}
        print(f"judge: {n} of {len(batches)} calls", flush=True)
    return out


def _row(name: str, c: Counts, auc: str, time_: str) -> str:
    precision = "n/a" if c.precision is None else f"{c.precision:.2f}"
    return f"| {name} | {auc} | {c.recall:.2f} | {precision} | {c.false_alarm_rate:.1%} | {time_} |"


def _measure(settings: Settings, claims: Sequence[LabelledClaim], root: Path) -> None:
    """Let the rules and the local models read every claim, and save what they say."""
    units = load_units(settings, root, with_context=True)
    engine = make_engine(settings)
    try:
        with make_session_factory(engine)() as session:
            topic_of = topics(units, same_rule_pairs(session))
    finally:
        engine.dispose()
    unit = find_units(claims, units)
    doubts = {"missing words": [missing_words(unit[c.id].search_text, c.claim) for c in claims]}
    ms = {"missing words": 0}
    for name, repo in MODELS.items():
        print(f"{name} ({repo}) ...", flush=True)
        model = OnnxEntailment(repo, settings.embedding_cache_dir)
        for part in ("quote", "clause", "context"):
            found, times = [], []
            for c in claims:
                u = unit[c.id]
                text = {"quote": c.quote, "clause": u.text, "context": u.search_text}[part]
                begin = time.perf_counter()
                found.append(model.infer(text, [c.claim])[0])
                times.append(time.perf_counter() - begin)
            doubts[f"{name}, {part}"] = [1 - f.proves for f in found]
            doubts[f"{name}, {part}, contradiction"] = [f.rules_out for f in found]
            took = round(1000 * median(times))
            ms[f"{name}, {part}"] = ms[f"{name}, {part}, contradiction"] = took
    _save(
        root / RESULTS / "scores.json",
        {
            "topic": {c.id: topic_of[c.instrument_key, paragraph(c.path)] for c in claims},
            "stopped_by_rules": [
                c.id for c, f in zip(claims, rule_flags(claims, unit), strict=True) if f
            ],
            "milliseconds": ms,
            "doubt": {
                name: {c.id: round(d, 4) for c, d in zip(claims, ds, strict=True)}
                for name, ds in doubts.items()
            },
        },
    )


def _save(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=1)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def report(
    claims: Sequence[LabelledClaim],
    scores: dict[str, Any],
    verdicts: dict[str, dict[str, str]],
) -> str:
    """Built from the saved scores, so that a changed label does not need the models again."""
    wrong = [c.wrong for c in claims]
    topic = [scores["topic"][c.id] for c in claims]
    real = [c for c in claims if c.origin == "gemini"]
    lines = [
        f"Claims: {len(claims)}, {sum(wrong)} of them wrong. Checked by a person: "
        f"{sum(c.verified for c in claims)}.",
        f"Real claims of Gemini: {len(real)}, {sum(c.wrong for c in real)} of them wrong. "
        "The rest was written for this test.",
    ]
    if not all(c.verified for c in claims):
        lines.append("DRAFT labels: do not quote these numbers until every claim is checked.")
    lines += [
        "",
        "| Checker | AUC (95%) | Wrong claims found | Precision | Right claims flagged | Time |",
        "|---|---|---|---|---|---|",
    ]

    rules = [c.id in scores["stopped_by_rules"] for c in claims]
    flags = {"rules only (Phase 3)": rules}
    lines.append(_row("rules only (Phase 3)", count(wrong, rules), "", "0 ms"))
    for name, by_id in scores["doubt"].items():
        doubt = [by_id[c.id] for c in claims]
        flags[name] = cross_validate(wrong, doubt, topic)
        auc, low, high = auc_interval(wrong, doubt, topic)
        shown = f"{auc:.2f} ({low:.2f} to {high:.2f})"
        took = f"{scores['milliseconds'][name]} ms"
        lines.append(_row(name, count(wrong, flags[name]), shown, took))
    in_app = [scores["doubt"][IN_APP][c.id] > LIMIT for c in claims]
    flags[f"in the app: {IN_APP} > {LIMIT}"] = in_app
    if verdicts:
        judged = [verdicts.get(c.id, {}).get("verdict") == "unsupported" for c in claims]
        flags["judge"] = judged
        flags["judge reads what the app doubts"] = [
            a and b for a, b in zip(in_app, judged, strict=True)
        ]
        flags["app or judge"] = [a or b for a, b in zip(in_app, judged, strict=True)]
    for name in list(flags)[len(scores["doubt"]) + 1 :]:
        lines.append(_row(name, count(wrong, flags[name]), "", ""))
    if verdicts:
        lines += [
            "",
            f"Judge against the labels: Cohen's kappa {kappa(wrong, flags['judge']):.2f}. "
            f"No clear verdict on {len(claims) - len(verdicts)} claims.",
        ]

    kinds = sorted({c.kind for c in claims if c.wrong})
    lines += ["", "| Wrong claims found, by kind | " + " | ".join(kinds) + " |"]
    lines.append("|---" * (len(kinds) + 1) + "|")
    for name, flagged in flags.items():
        cells = []
        for k in kinds:
            of_kind = [f for c, f in zip(claims, flagged, strict=True) if c.wrong and c.kind == k]
            cells.append(f"{sum(of_kind)} of {len(of_kind)}")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")

    shares = " | ".join(f"{s:.0%}" for s in REAL_SHARE_WRONG)
    lines += ["", f"| Flagged claims that are really wrong, if this share is wrong: | {shares} |"]
    lines.append("|---" * (len(REAL_SHARE_WRONG) + 1) + "|")
    for name, flagged in flags.items():
        n = count(wrong, flagged)
        at = [precision_at(s, n.recall, n.false_alarm_rate) for s in REAL_SHARE_WRONG]
        lines.append(f"| {name} | " + " | ".join(f"{p:.0%}" for p in at) + " |")
    return "\n".join(lines)


def _report(claims: Sequence[LabelledClaim], root: Path) -> None:
    folder = root / RESULTS
    scores = json.loads((folder / "scores.json").read_text(encoding="utf-8"))
    saved = folder / "judge.json"
    verdicts = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    text = report(claims, scores, verdicts)
    (folder / "report.md").write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"\n{text}\n\nwritten to {folder}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("eval", help="let the local models read the labelled claims, then report")
    sub.add_parser("judge", help="let Gemini read them, then report")
    sub.add_parser("report", help="only write the report again, for example after a label changed")
    args = ap.parse_args(argv)
    settings, claims = get_settings(), read_claims(args.root / CLAIMS)
    try:
        if args.command == "eval":
            _measure(settings, claims, args.root)
        elif args.command == "judge":
            unit = find_units(claims, load_units(settings, args.root, with_context=True))
            _save(args.root / RESULTS / "judge.json", _judge(settings, claims, unit))
        _report(claims, args.root)
    except LLMError as e:
        print(f"Stopped: {e}\nSaved replies are kept: run the same command again to go on.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
