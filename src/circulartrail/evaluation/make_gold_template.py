"""Write the empty gold sheet: 100 footnotes of the KYC page, chosen at random, fixed seed.

    uv run python -m circulartrail.evaluation.make_gold_template 165 \
        evaluation/gold/footnote_relations_v1.csv

The seed is fixed so the same 100 footnotes come out every time and the sample can be
checked. A random sample, not "the first 100", so easy early footnotes do not dominate.
The sheet is pre-filled with footnote numbers only; the labeller fills the rest from the page.
"""

import argparse
import csv
import random
import sys
from pathlib import Path

from circulartrail.evaluation.relations import GOLD_COLUMNS

SEED = 20261220
SAMPLE_SIZE = 100


def sample(total: int, size: int = SAMPLE_SIZE, seed: int = SEED) -> list[int]:
    return sorted(random.Random(seed).sample(range(1, total + 1), size))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="circulartrail.evaluation.make_gold_template")
    ap.add_argument("total_footnotes", type=int)
    ap.add_argument("out", type=Path)
    args = ap.parse_args(argv)
    if args.out.exists():
        raise SystemExit(f"{args.out} exists; refusing to overwrite labels")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=GOLD_COLUMNS)
        w.writeheader()
        for n in sample(args.total_footnotes):
            w.writerow({"footnote": n})
    print(f"wrote {args.out} with {SAMPLE_SIZE} footnotes (seed {SEED})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
