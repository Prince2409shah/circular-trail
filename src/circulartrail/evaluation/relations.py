"""Score footnote relation extraction against the hand-labelled gold set (Phase 1.3).

    uv run python -m circulartrail.evaluation.relations \
        data/interim/md-kyc-2016-current.json evaluation/gold/footnote_relations_v1.csv

Matching is strict: a predicted edge counts only if footnote, target clause, change kind,
source document and date all equal a gold row. Partly right is wrong. Scores are given per
change kind and overall, as precision, recall and F1. Only footnotes in the gold file are
scored, so the 65 unsampled footnotes cannot add false positives.

Rows whose change_kind is blank are not labelled yet; the footnote is left out and counted.
"""

import argparse
import csv
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from circulartrail.ingestion.footnotes import cited_date, normalise_rbi_reference
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.relations import extract_relations

GOLD_COLUMNS = ["footnote", "target_path", "change_kind", "source_ref", "effective_on", "notes"]
NO_EDGE = "none"  # change_kind for a footnote that records no change (e.g. a plain note)

_GSR = re.compile(r"G\.?\s*S\.?\s*R\.?\s*(\d+)", re.IGNORECASE)
_ID = re.compile(r"^\s*(?:Id\s*)?(\d{4,6})\s*$", re.IGNORECASE)

Edge = tuple[str, str, str, str, date | None]  # footnote, target, kind, source key, date


@dataclass(frozen=True)
class Score:
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def source_key(text: str) -> str:
    """Map how a labeller writes the source to the extractor's key.

    Accepts the reference as printed ("DOR.AML.REC.111/14.01.001/2023-24"), a Gazette number
    ("G.S.R. 538(E)"), "amendment dated April 20, 2018", or a bare link Id ("12497").
    Spelling noise is removed the same way for both sides; anything else is compared as is.
    """
    if ref := normalise_rbi_reference(text):
        key = ref[1]
        if "-no-serial-" in key and (d := cited_date(text)):
            key = f"{key}-{d.isoformat()}"
        return key
    if m := _GSR.search(text):
        return f"goi-gsr-{m[1]}e"
    if "amendment" in text.lower() and (d := cited_date(text)):
        return f"rbi-amendment-{d.isoformat()}"
    if m := _ID.match(text):
        return f"rbi-notification-{m[1]}"
    return text.strip().lower()


def read_gold(path: Path) -> tuple[set[str], set[Edge], int]:
    """Return (labelled footnotes, gold edges, unlabelled footnote count)."""
    labelled: set[str] = set()
    unlabelled: set[str] = set()
    edges: set[Edge] = set()
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            number = row["footnote"].strip()
            kind = row["change_kind"].strip().lower()
            if not kind:
                unlabelled.add(number)
                continue
            labelled.add(number)
            if kind == NO_EDGE:
                continue
            when = row["effective_on"].strip()
            edges.add(
                (
                    number,
                    row["target_path"].strip(),
                    kind,
                    source_key(row["source_ref"]),
                    date.fromisoformat(when) if when else None,
                )
            )
    return labelled, edges, len(unlabelled - labelled)


def predicted_edges(doc: ParsedDocument, footnotes: set[str]) -> set[Edge]:
    out: set[Edge] = set()
    for e in extract_relations(doc).edges:
        ch = e.change
        if ch.number in footnotes and ch.source and ch.change_kind:
            out.add((ch.number, e.target_path, ch.change_kind, ch.source.key, ch.effective_on))
    return out


def score(gold: set[Edge], pred: set[Edge], kind: str | None = None) -> Score:
    def pick(edges: Iterable[Edge]) -> set[Edge]:
        return {e for e in edges if kind is None or e[2] == kind}

    g, p = pick(gold), pick(pred)
    return Score(tp=len(g & p), fp=len(p - g), fn=len(g - p))


def report(doc: ParsedDocument, gold_path: Path) -> str:
    labelled, gold, unlabelled = read_gold(gold_path)
    pred = predicted_edges(doc, labelled)
    lines = [
        f"gold: {gold_path} ({len(labelled)} footnotes labelled, {unlabelled} not yet)",
        f"{'kind':<10} {'tp':>4} {'fp':>4} {'fn':>4} {'P':>6} {'R':>6} {'F1':>6}",
    ]
    for kind in ("amended", "inserted", "deleted", None):
        s = score(gold, pred, kind)
        lines.append(
            f"{kind or 'all':<10} {s.tp:>4} {s.fp:>4} {s.fn:>4} "
            f"{s.precision:>6.3f} {s.recall:>6.3f} {s.f1:>6.3f}"
        )
    misses = sorted(gold - pred, key=lambda e: (int(e[0]) if e[0].isdigit() else 0, e))
    extras = sorted(pred - gold, key=lambda e: (int(e[0]) if e[0].isdigit() else 0, e))
    lines += ["", f"missed ({len(misses)}):", *[f"  {m}" for m in misses[:50]]]
    lines += [f"wrong or extra ({len(extras)}):", *[f"  {x}" for x in extras[:50]]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="circulartrail.evaluation.relations")
    ap.add_argument("parsed_json", type=Path)
    ap.add_argument("gold_csv", type=Path)
    args = ap.parse_args(argv)
    doc = ParsedDocument.model_validate(json.loads(args.parsed_json.read_text(encoding="utf-8")))
    print(report(doc, args.gold_csv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
