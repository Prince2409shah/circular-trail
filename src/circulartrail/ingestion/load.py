"""Write a ParsedDocument to disk (JSON) and to the database.

Idempotent by design: running it twice on the same file leaves the same rows.
- instruments: upsert on instrument_key
- source_files: insert once per doc_key; the same doc_key with different bytes is an error
- provisions: upsert on (instrument_id, path), only for role=current pages
- relations (Phase 1.3): upsert on the uq_relations_edge constraint, only for current pages
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from circulartrail.ingestion.corpus import CorpusEntry, CorpusError
from circulartrail.ingestion.footnotes import SourceRef
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.relations import PlannedEdge, extract_relations
from circulartrail.storage.models import Instrument, Provision, Relation, SourceFile

# Only RBI notification pages carry the Id that footnote links use. The Master Direction
# page (BS_ViewMasDirections.aspx?id=...) has a different numbering, so it is not matched.
_NOTIFICATION_ID = re.compile(r"NotificationUser\.aspx\?Id=(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class LoadResult:
    instrument_id: int
    source_file_id: int
    source_file_created: bool
    provisions_upserted: int


def write_json(doc: ParsedDocument, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{doc.doc_key}.json"
    path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
    return path


def _upsert_instrument(session: Session, doc: ParsedDocument, entry: CorpusEntry) -> int:
    values = {
        "instrument_key": entry.instrument_key,
        "regulator": entry.regulator,
        "instrument_type": entry.instrument_type,
        "title": doc.title,
        "issued_on": doc.issued_on,
        "reference_no": doc.reference_lines[0] if doc.reference_lines else None,
    }
    stmt = insert(Instrument).values(**values)
    if entry.role == "current":
        # The current page is the authority for the instrument's title and reference.
        stmt = stmt.on_conflict_do_update(
            index_elements=[Instrument.instrument_key],
            set_={k: stmt.excluded[k] for k in ("title", "issued_on", "reference_no")},
        )
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=[Instrument.instrument_key])
    session.execute(stmt)
    instrument_id = session.scalar(
        select(Instrument.id).where(Instrument.instrument_key == entry.instrument_key)
    )
    assert instrument_id is not None
    return instrument_id


def _ensure_source_file(
    session: Session, doc: ParsedDocument, entry: CorpusEntry, instrument_id: int
) -> tuple[int, bool]:
    existing = session.scalars(
        select(SourceFile).where(SourceFile.doc_key == entry.doc_key)
    ).one_or_none()
    if existing is not None:
        if existing.sha256 != doc.source_sha256:
            raise CorpusError(
                f"{entry.doc_key} is already loaded with different bytes; "
                "save the new page under a new doc_key"
            )
        return existing.id, False
    sf = SourceFile(
        instrument_id=instrument_id,
        doc_key=entry.doc_key,
        source_url=entry.source_url,
        saved_as=entry.saved_as.as_posix(),
        sha256=doc.source_sha256,
        retrieved_on=entry.retrieved_on,
        updated_as_on=doc.updated_as_on,
    )
    session.add(sf)
    session.flush()
    return sf.id, True


def _upsert_provisions(session: Session, doc: ParsedDocument, instrument_id: int) -> int:
    rows = [
        {"instrument_id": instrument_id, "path": p.path, "heading": p.heading, "ordinal": p.ordinal}
        for p in doc.provisions
    ]
    if not rows:
        return 0
    stmt = insert(Provision).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Provision.instrument_id, Provision.path],
        set_={"heading": stmt.excluded.heading, "ordinal": stmt.excluded.ordinal},
    )
    session.execute(stmt)
    return len(rows)


def load_document(session: Session, doc: ParsedDocument, entry: CorpusEntry) -> LoadResult:
    """Load one parsed page. The caller owns the transaction (commit or roll back)."""
    if doc.doc_key != entry.doc_key:
        raise CorpusError(f"parsed {doc.doc_key!r} but corpus entry is {entry.doc_key!r}")
    paths = [p.path for p in doc.provisions]
    if len(paths) != len(set(paths)):
        dupes = sorted({p for p in paths if paths.count(p) > 1})
        raise CorpusError(f"{doc.doc_key}: duplicate provision paths {dupes[:10]}")

    instrument_id = _upsert_instrument(session, doc, entry)
    if entry.role == "current":
        _set_rbi_id(session, entry, instrument_id)
    source_file_id, created = _ensure_source_file(session, doc, entry, instrument_id)
    upserted = _upsert_provisions(session, doc, instrument_id) if entry.role == "current" else 0
    return LoadResult(instrument_id, source_file_id, created, upserted)


def _set_rbi_id(session: Session, entry: CorpusEntry, instrument_id: int) -> None:
    m = _NOTIFICATION_ID.search(entry.source_url)
    if not m:
        return
    rbi_id = int(m[1])
    holder = session.scalar(select(Instrument).where(Instrument.rbi_id == rbi_id))
    if holder is not None and holder.id != instrument_id:
        # A footnote-only placeholder already owns this Id: it was loaded before the page
        # itself. Merging two instruments moves relations, so it is not done silently.
        raise CorpusError(
            f"{entry.doc_key}: RBI Id {rbi_id} already belongs to {holder.instrument_key!r}; "
            "merge that instrument into this one before loading"
        )
    inst = session.get(Instrument, instrument_id)
    assert inst is not None
    inst.rbi_id = rbi_id
    session.flush()


# --- Phase 1.3: relations from footnotes ---------------------------------------------------

# On a re-run these may change (better wording, a fixed date basis); the edge columns may not.
_EDGE_UPDATABLE = ("change_kind", "effective_basis", "evidence_text", "evidence_source_file_id")


@dataclass
class RelationLoadResult:
    edges_planned: int = 0
    edges_written: int = 0
    source_instruments: int = 0
    footnotes_skipped: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    counts_by_kind: dict[str, int] = field(default_factory=dict)


def _source_instrument(session: Session, src: SourceRef, edge: PlannedEdge) -> int:
    """Find or create the instrument that made a change. An RBI Id match wins over the key."""
    if src.rbi_id is not None:
        found = session.scalar(select(Instrument.id).where(Instrument.rbi_id == src.rbi_id))
        if found is not None:
            return found
    when = edge.change.effective_on
    title = f"{src.reference} dated {when:%B} {when.day}, {when.year}" if when else src.reference
    stmt = (
        insert(Instrument)
        .values(
            instrument_key=src.key,
            regulator=src.regulator,
            instrument_type=src.instrument_type,
            title=title,
            reference_no=src.reference if src.instrument_type != "amendment" else None,
            issued_on=when,
            rbi_id=src.rbi_id,
        )
        .on_conflict_do_nothing(index_elements=[Instrument.instrument_key])
    )
    session.execute(stmt)
    found = session.scalar(select(Instrument.id).where(Instrument.instrument_key == src.key))
    assert found is not None
    return found


def load_relations(
    session: Session, doc: ParsedDocument, entry: CorpusEntry, instrument_id: int
) -> RelationLoadResult:
    """Write the page's footnote relations. Call after load_document for every page.

    Snapshot pages are skipped: their footnotes repeat the current page's, and their paths
    are not provisions. Running this twice leaves the same rows (ON CONFLICT on the edge).
    """
    result = RelationLoadResult()
    if entry.role != "current":
        return result
    plan = extract_relations(doc)
    result.footnotes_skipped = plan.skipped
    result.warnings = list(plan.warnings)
    result.counts_by_kind = plan.counts_by_kind()
    result.edges_planned = len(plan.edges)

    source_file_id = session.scalar(
        select(SourceFile.id).where(SourceFile.doc_key == entry.doc_key)
    )
    provision_ids: dict[str, int] = {
        path: pid
        for path, pid in session.execute(
            select(Provision.path, Provision.id).where(Provision.instrument_id == instrument_id)
        )
    }

    rows: dict[tuple[object, ...], dict[str, object]] = {}
    sources: set[int] = set()
    for edge in plan.edges:
        ch, src = edge.change, edge.change.source
        assert src is not None and ch.relation_type is not None  # skipped ones have no edge
        source_id = _source_instrument(session, src, edge)
        sources.add(source_id)
        if source_id == instrument_id:
            result.warnings.append(f"footnote {ch.number}: cites the page itself; no edge")
            continue
        target_provision_id = provision_ids.get(edge.target_path)
        if target_provision_id is None:
            result.warnings.append(
                f"footnote {ch.number}: target {edge.target_path!r} is not a loaded provision"
            )
            continue
        # Same columns as uq_relations_edge: two footnotes for one change become one row.
        edge_key = (ch.relation_type, source_id, target_provision_id, ch.effective_on)
        if edge_key in rows:
            kept = rows[edge_key]
            if kept["change_kind"] != ch.change_kind:
                result.warnings.append(
                    f"footnote {ch.number}: same edge as {kept['evidence_text']!s:.20} but "
                    f"says {ch.change_kind!r}, not {kept['change_kind']!r}; first one kept"
                )
            continue
        rows[edge_key] = {
            "relation_type": ch.relation_type,
            "change_kind": ch.change_kind,
            "source_instrument_id": source_id,
            "source_provision_id": None,
            "target_instrument_id": instrument_id,
            "target_provision_id": target_provision_id,
            "effective_on": ch.effective_on,
            "effective_basis": ch.effective_basis,
            "evidence_text": edge.evidence,
            "evidence_source_file_id": source_file_id,
            "extraction_method": "footnote_regex",
        }

    result.source_instruments = len(sources)
    if rows:
        stmt = insert(Relation).values(list(rows.values()))
        stmt = stmt.on_conflict_do_update(
            constraint="uq_relations_edge",
            set_={
                k: stmt.excluded[k]
                for k in (
                    "change_kind",
                    "effective_basis",
                    "evidence_text",
                    "evidence_source_file_id",
                )
            },
        )
        session.execute(stmt)
    result.edges_written = len(rows)
    return result
