"""Command line: parse or load the saved pages listed in corpus/.

    uv run python -m circulartrail.ingestion.cli report  [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli parse   [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli relations [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli load    [DOC_KEY ...]
    uv run python -m circulartrail.ingestion.cli ingest

ingest is the one command for Phase 1: migrate the database to head, parse and load every
document (pages, footnote relations, versions, clause mapping, references) in one transaction,
then print a fingerprint of every table. Running it twice must print the same fingerprint.

With no DOC_KEY, every document in corpus/documents.csv is processed.
parse writes data/interim/<doc_key>.json; relations prints the footnote edges it would write
(no database); load writes documents, then footnote relations, to PostgreSQL.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from circulartrail.ingestion.corpus import CorpusEntry, read_corpus, verify_file
from circulartrail.ingestion.load import (
    load_document,
    load_equivalences,
    load_references,
    load_relations,
    load_supersession,
    load_versions,
    write_json,
)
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


def _plan_report(docs: list[tuple[CorpusEntry, ParsedDocument]]) -> None:
    """Phase 1.4 dry run: versions and clause mapping, no database."""
    from circulartrail.ingestion.mapping import map_clauses
    from circulartrail.ingestion.versions import plan_versions

    current = {e.instrument_key: (e, d) for e, d in docs if e.role == "current"}
    for key, (entry, doc) in current.items():
        if doc.issued_on is None:
            continue
        snaps = [d for e, d in docs if e.role == "snapshot" and e.instrument_key == key]
        plan = plan_versions(doc, doc.issued_on, snaps)
        hows = Counter(v.how.split()[0] for v in plan.versions)
        print(
            f"== versions {entry.doc_key}: {len(plan.versions)} {dict(hows)}; "
            f"gaps={sum(len(g) for g in plan.gaps.values())} "
            f"corroborated={plan.corroborated} warnings={len(plan.warnings)}"
        )
        for w in plan.warnings[:40]:
            print(f"     - {w}")
        for path, gaps in list(plan.gaps.items())[:40]:
            print(f"     gap {path}: {[(str(a), str(b)) for a, b in gaps]}")
        for fill in plan.snapshot_matches[:40]:
            print(f"     snapshot fill {fill}")
    for entry, doc in current.values():
        if entry.replaces and entry.replaces in current:
            res = map_clauses(doc, current[entry.replaces][1])
            reasons = Counter(r.split(":")[0].split(" (")[0] for r in res.unmapped.values())
            print(
                f"== mapping {entry.doc_key} -> {entry.replaces}: mapped={len(res.matches)} "
                f"unmapped={len(res.unmapped)} {dict(reasons)}"
            )
            scores = sorted(m.score for m in res.matches)
            if scores:
                print(f"     score min={scores[0]} median={scores[len(scores) // 2]}")
            for m in res.matches[:25]:
                print(f"     {m.new_path} ~ {m.old_path} ({m.score})")


def _migrate(root: Path) -> None:
    from alembic import command
    from alembic.config import Config

    from circulartrail.config import get_settings

    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def _selected(root: Path, keys: list[str]) -> list[CorpusEntry]:
    corpus = read_corpus(root)
    unknown = [k for k in keys if k not in corpus]
    if unknown:
        raise SystemExit(f"unknown doc_key(s): {unknown}; known: {sorted(corpus)}")
    return [corpus[k] for k in (keys or sorted(corpus))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="circulartrail.ingestion.cli")
    ap.add_argument("command", choices=["report", "parse", "relations", "load", "ingest"])
    ap.add_argument("doc_keys", nargs="*")
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    args = ap.parse_args(argv)

    if args.command == "ingest":
        if args.doc_keys:
            raise SystemExit("ingest always processes the whole corpus; drop the DOC_KEYs")
        _migrate(args.root)
        args.command = "load"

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

    if args.command == "relations":
        _plan_report(docs)

    if args.command == "load":
        # Imported here so `report` and `parse` work without a database.
        from circulartrail.storage.db import make_engine, make_session_factory
        from circulartrail.storage.queries import fingerprint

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
                        f"upserted={rr.edges_written} sources={rr.source_instruments} "
                        f"footnotes_by_kind={rr.counts_by_kind} "
                        f"skipped={len(rr.footnotes_skipped)} warnings={len(rr.warnings)}"
                    )
            # Versions need the relations (change dates); snapshots of the same instrument
            # supply wording for periods the current page and footnotes do not cover.
            current = {e.instrument_key: (e, d, i) for e, d, i in loaded if e.role == "current"}
            for key, (entry, doc, instrument_id) in current.items():
                snaps = [
                    d for e, d, _ in loaded if e.role == "snapshot" and e.instrument_key == key
                ]
                vr = load_versions(session, doc, instrument_id, snaps)
                print(
                    f"   versions {entry.doc_key}: planned={vr.planned} "
                    f"rewritten={vr.provisions_rewritten} unchanged={vr.provisions_unchanged} "
                    f"gaps={vr.gaps} snapshot_fills={vr.snapshot_fills} "
                    f"corroborated={vr.corroborated} warnings={len(vr.warnings)}"
                )
                for w in vr.warnings[:40]:
                    print(f"     - {w}")
            for _key, (entry, doc, instrument_id) in current.items():
                if entry.replaces is None:
                    continue
                if entry.replaces not in current:
                    print(f"   mapping {entry.doc_key}: {entry.replaces} not loaded; skipped")
                    continue
                _, old_doc, old_id = current[entry.replaces]
                mr = load_equivalences(session, doc, instrument_id, old_doc, old_id)
                print(
                    f"   mapping {entry.doc_key} -> {entry.replaces}: mapped={mr.mapped} "
                    f"unmapped={mr.unmapped} removed_stale={mr.removed_stale}"
                )
                load_supersession(session, doc, instrument_id, old_id)
            for key, (entry, _doc, instrument_id) in current.items():
                # An amendment's "paragraph 63" is a paragraph of the document it amends.
                if entry.instrument_type == "amendment":
                    continue
                refs = load_references(session, instrument_id)
                print(
                    f"   references {key}: written={refs.written} unsure={refs.unsure} "
                    f"unresolved={refs.unresolved}"
                )
            session.flush()
            print("== fingerprint (table: rows md5)")
            for table, (count, digest) in fingerprint(session).items():
                print(f"   {table}: {count} {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
