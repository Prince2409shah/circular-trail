"""Command line: parse or load the saved pages listed in corpus/.

    uv run python -m circulartrail.ingestion.cli report  [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli parse   [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli relations [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli load    [DOC_KEY ...]

With no DOC_KEY, every document in corpus/documents.csv is processed.
parse writes data/interim/<doc_key>.json; relations prints the footnote edges it would write
(no database); load writes documents, then footnote relations, to PostgreSQL.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from circulartrail.ingestion.corpus import CorpusEntry, read_corpus, verify_file
from circulartrail.ingestion.load import load_document, load_relations, write_json
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.parse import parse_file
from circulartrail.ingestion.relations import extract_relations


def _report(doc: ParsedDocument) -> str:
    tops = doc.top_level_numbers()
    styles = Counter(p.label_source for p in doc.provisions)
    lines = [
        f"== {doc.doc_key}: {doc.title}",
        f"   updated_as_on={doc.updated_as_on} issued_on={doc.issued_on}",
        f"   provisions={len(doc.provisions)} (labels: {dict(styles)}) "
        f"deleted={sum(p.is_deleted for p in doc.provisions)} footnotes={len(doc.footnotes)}",
        f"   top-level ({len(tops)}): {' '.join(tops)}",
        f"   annexes: {sorted({p.annex for p in doc.provisions if p.annex})}",
        f"   warnings ({len(doc.warnings)}):",
        *[f"     - {w}" for w in doc.warnings[:40]],
    ]
    return "\n".join(lines)


def _relations_report(doc: ParsedDocument) -> str:
    plan = extract_relations(doc)
    kinds = Counter(e.change.relation_type for e in plan.edges)
    lines = [
        f"   footnote relations: {len(plan.edges)} edges {dict(kinds)}; "
        f"footnotes by kind {plan.counts_by_kind()}; skipped {len(plan.skipped)}",
        *[f"     - skipped footnote {n}: {why}" for n, why in plan.skipped.items()],
        f"   relation warnings ({len(plan.warnings)}):",
        *[f"     - {w}" for w in plan.warnings[:60]],
    ]
    return "\n".join(lines)


def _selected(root: Path, keys: list[str]) -> list[CorpusEntry]:
    corpus = read_corpus(root)
    unknown = [k for k in keys if k not in corpus]
    if unknown:
        raise SystemExit(f"unknown doc_key(s): {unknown}; known: {sorted(corpus)}")
    return [corpus[k] for k in (keys or sorted(corpus))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="circulartrail.ingestion.cli")
    ap.add_argument("command", choices=["report", "parse", "relations", "load"])
    ap.add_argument("doc_keys", nargs="*")
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    args = ap.parse_args(argv)

    entries = _selected(args.root, args.doc_keys)
    docs = []
    for entry in entries:
        verify_file(entry)
        doc = parse_file(entry.saved_as, entry.doc_key)
        docs.append((entry, doc))
        print(_report(doc))
        if args.command == "relations" and entry.role == "current":
            print(_relations_report(doc))
        if args.command in ("parse", "load"):
            out = write_json(doc, args.root / "data" / "interim")
            print(f"   wrote {out}")

    if args.command == "load":
        # Imported here so `report` and `parse` work without a database.
        from circulartrail.storage.db import make_engine, make_session_factory

        sessions = make_session_factory(make_engine())
        with sessions.begin() as session:  # one transaction: all documents or none
            loaded = []
            for entry, doc in docs:
                r = load_document(session, doc, entry)
                loaded.append((entry, doc, r.instrument_id))
                print(
                    f"   loaded {entry.doc_key}: instrument_id={r.instrument_id} "
                    f"source_file_id={r.source_file_id} new_file={r.source_file_created} "
                    f"provisions_upserted={r.provisions_upserted}"
                )
            # Relations after all pages, so a footnote that links to another loaded page
            # (C's footnote links to D) finds that page's instrument by its RBI Id.
            for entry, doc, instrument_id in loaded:
                rr = load_relations(session, doc, entry, instrument_id)
                if entry.role == "current":
                    print(
                        f"   relations {entry.doc_key}: planned={rr.edges_planned} "
                        f"written={rr.edges_written} sources={rr.source_instruments} "
                        f"footnotes_by_kind={rr.counts_by_kind} "
                        f"skipped={len(rr.footnotes_skipped)} warnings={len(rr.warnings)}"
                    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
