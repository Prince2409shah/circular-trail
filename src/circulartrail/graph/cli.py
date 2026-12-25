"""Look at the links around one clause.

uv run python -m circulartrail.graph.cli trail rbi-md-kyc-2016 "38(a)(ii)" --as-of 2024-06-01
uv run python -m circulartrail.graph.cli links rbi-nbfc-kyc-2025 "28(iii)" --hops 2
uv run python -m circulartrail.graph.cli compare rbi-md-kyc-2016 "3(a)(iv)" 2020-01-01 2024-01-01
uv run python -m circulartrail.graph.cli chain rbi-md-kyc-2016
"""

import argparse
import sys
from datetime import date

from circulartrail.graph import compare, trail
from circulartrail.storage.db import make_engine, make_session_factory
from circulartrail.storage.queries import amendment_chain, linked_clauses


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    t = sub.add_parser("trail", help="which wording applied, and who changed it")
    n = sub.add_parser("links", help="the clauses this clause points to")
    c = sub.add_parser("compare", help="what changed between two days")
    for p in (t, n, c):
        p.add_argument("instrument")
        p.add_argument("path")
    for p in (t, n):
        p.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    n.add_argument("--hops", type=int, default=1)
    c.add_argument("start", type=date.fromisoformat)
    c.add_argument("end", type=date.fromisoformat)
    d = sub.add_parser("chain", help="every document that amended or replaced this one")
    d.add_argument("instrument")
    args = ap.parse_args(argv)

    engine = make_engine()
    sessions = make_session_factory(engine)
    reader = trail.TrailReader(sessions)
    try:
        if args.command == "trail":
            print(trail.describe(reader.trail(args.instrument, args.path, args.as_of)))
        elif args.command == "compare":
            result = compare.compare(reader, args.instrument, args.path, args.start, args.end)
            print(compare.describe(result))
        elif args.command == "links":
            with sessions() as session:
                rows = linked_clauses(session, args.instrument, args.path, args.as_of, args.hops)
            print("\n".join(f"{step} step(s): {path}" for path, step in rows) or "no links")
        else:
            with sessions() as session:
                links = amendment_chain(session, args.instrument)
            seen = {
                (x.depth, x.effective_on or date.max, x.source_key, x.target_key) for x in links
            }
            for depth, day, source, target in sorted(seen):
                print(f"step {depth}: {day} {source} -> {target}")
    except (LookupError, ValueError) as e:
        print(e)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
