"""Write a ParsedDocument to disk (JSON) and to the database.

Idempotent by design: running it twice on the same file leaves the same rows.
- instruments: upsert on instrument_key
- source_files: insert once per doc_key; the same doc_key with different bytes is an error
- provisions: upsert on (instrument_id, path), only for role=current pages
- relations (Phase 1.3): upsert on the uq_relations_edge constraint, only for current pages
- provision_versions (Phase 1.4): rebuilt per provision only when the planned set differs
- EQUIVALENT_TO (Phase 1.4): clause mapping to the replaced instrument, rebuilt the same way
- SUPERSEDES and REFERS_TO (Phase 4.1): deleted and written again on every run
"""

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import Range, insert
from sqlalchemy.orm import Session

from circulartrail.graph.references import find_references
from circulartrail.ingestion.corpus import CorpusEntry, CorpusError
from circulartrail.ingestion.footnotes import SourceRef
from circulartrail.ingestion.mapping import map_clauses
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.relations import PlannedEdge, extract_relations
from circulartrail.ingestion.versions import plan_versions
from circulartrail.storage.models import (
    Instrument,
    Provision,
    ProvisionVersion,
    Relation,
    SourceFile,
)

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
    when = edge.change.issued_on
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


# --- Phase 1.4: versions and clause mapping ------------------------------------------------


@dataclass
class VersionLoadResult:
    planned: int = 0
    provisions_rewritten: int = 0
    provisions_unchanged: int = 0
    gaps: int = 0
    corroborated: int = 0
    snapshot_fills: int = 0
    warnings: list[str] = field(default_factory=list)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_ids(session: Session, doc_keys: list[str]) -> dict[str, int]:
    rows = session.execute(
        select(SourceFile.doc_key, SourceFile.id).where(SourceFile.doc_key.in_(doc_keys))
    )
    return {k: i for k, i in rows}


def _provision_ids(session: Session, instrument_id: int) -> dict[str, int]:
    rows = session.execute(
        select(Provision.path, Provision.id).where(Provision.instrument_id == instrument_id)
    )
    return {path: pid for path, pid in rows}


def load_versions(
    session: Session,
    doc: ParsedDocument,
    instrument_id: int,
    snapshots: list[ParsedDocument],
) -> VersionLoadResult:
    """Write each provision's versions. A provision whose planned versions equal the stored
    ones is left alone; otherwise its versions are replaced (they are derived data)."""
    result = VersionLoadResult()
    if doc.issued_on is None:
        result.warnings.append(f"{doc.doc_key}: no issue date; versions not built")
        return result
    plan = plan_versions(doc, doc.issued_on, snapshots)
    result.planned = len(plan.versions)
    result.gaps = sum(len(g) for g in plan.gaps.values())
    result.corroborated = plan.corroborated
    result.snapshot_fills = len(plan.snapshot_matches)
    result.warnings = list(plan.warnings)

    files = _file_ids(session, [doc.doc_key, *(s.doc_key for s in snapshots)])
    pids = _provision_ids(session, instrument_id)
    wanted: dict[int, set[tuple[str, object, object, str, int]]] = {}
    texts: dict[str, str] = {}
    for v in plan.versions:
        pid = pids.get(v.path)
        if pid is None:
            result.warnings.append(f"{v.path}: not a loaded provision; version skipped")
            continue
        sha = _sha(v.text)
        texts[sha] = v.text
        wanted.setdefault(pid, set()).add((sha, v.valid_from, v.valid_to, v.basis, files[v.source]))

    existing: dict[int, set[tuple[str, object, object, str, int]]] = {}
    rows = session.execute(
        select(ProvisionVersion).where(ProvisionVersion.provision_id.in_(list(wanted)))
    ).scalars()
    for r in rows:
        existing.setdefault(r.provision_id, set()).add(
            (
                r.text_sha256,
                r.valid_period.lower,
                r.valid_period.upper,
                r.valid_from_basis,
                r.source_file_id,
            )
        )

    for pid, versions in wanted.items():
        if existing.get(pid) == versions:
            result.provisions_unchanged += 1
            continue
        session.execute(delete(ProvisionVersion).where(ProvisionVersion.provision_id == pid))
        session.add_all(
            ProvisionVersion(
                provision_id=pid,
                text=texts[sha],
                text_sha256=sha,
                valid_period=Range(start, end, bounds="[)"),
                valid_from_basis=basis,
                source_file_id=file_id,
            )
            for sha, start, end, basis, file_id in sorted(versions, key=lambda t: str(t[1]))
        )
        result.provisions_rewritten += 1
    session.flush()
    return result


@dataclass
class MappingLoadResult:
    mapped: int = 0
    unmapped: int = 0
    removed_stale: int = 0
    unmapped_reasons: dict[str, str] = field(default_factory=dict)


def load_equivalences(
    session: Session,
    new: ParsedDocument,
    new_instrument_id: int,
    old: ParsedDocument,
    old_instrument_id: int,
) -> MappingLoadResult:
    """EQUIVALENT_TO links from each clause of `new` to its counterpart in `old`."""
    mapping = map_clauses(new, old)
    result = MappingLoadResult(
        mapped=len(mapping.matches),
        unmapped=len(mapping.unmapped),
        unmapped_reasons=mapping.unmapped,
    )
    new_ids = _provision_ids(session, new_instrument_id)
    old_ids = _provision_ids(session, old_instrument_id)
    file_id = _file_ids(session, [new.doc_key]).get(new.doc_key)
    rows = [
        {
            "relation_type": "EQUIVALENT_TO",
            "source_instrument_id": new_instrument_id,
            "source_provision_id": new_ids[m.new_path],
            "target_instrument_id": old_instrument_id,
            "target_provision_id": old_ids[m.old_path],
            # The 2025 Directions took effect when published; the date is the issue date.
            "effective_on": new.issued_on,
            "effective_basis": "inferred" if new.issued_on else None,
            "evidence_text": f"text similarity {m.score:.2f}: {m.new_path} ~ {m.old_path}",
            "evidence_source_file_id": file_id,
            "extraction_method": "text_similarity",
            "confidence": m.score,
        }
        for m in mapping.matches
        if m.new_path in new_ids and m.old_path in old_ids
    ]
    keep = {(r["source_provision_id"], r["target_provision_id"]) for r in rows}
    stale = [
        r.id
        for r in session.scalars(
            select(Relation).where(
                Relation.source_instrument_id == new_instrument_id,
                Relation.relation_type == "EQUIVALENT_TO",
                Relation.extraction_method == "text_similarity",
            )
        )
        if (r.source_provision_id, r.target_provision_id) not in keep
    ]
    if stale:
        session.execute(delete(Relation).where(Relation.id.in_(stale)))
    result.removed_stale = len(stale)
    if rows:
        stmt = insert(Relation).values(rows)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_relations_edge",
            set_={k: stmt.excluded[k] for k in ("evidence_text", "confidence", "effective_basis")},
        )
        session.execute(stmt)
    return result


# --- Phase 4.1: links between documents and between clauses --------------------------------

# A replaced wording uses the paragraph numbers of its own time, but our paths come from the
# last page. "Paragraph 3(a)(vi)" meant officially valid documents in 2016 and means the KYC
# registry today. Such links are kept for people to see and never used in search.
CURRENT_WORDING = 1.0
REPLACED_WORDING = 0.5
_REPEAL = re.compile(r"\b(?:stands?|are)\s+repealed\b", re.IGNORECASE)


@dataclass
class ReferenceLoadResult:
    written: int = 0
    unsure: int = 0
    unresolved: list[str] = field(default_factory=list)


def load_supersession(
    session: Session, new: ParsedDocument, new_instrument_id: int, old_instrument_id: int
) -> None:
    """One document-level SUPERSEDES link, from the `replaces` column of documents.csv.

    A person filled in that column; the repeal clause of the new document is the evidence.
    """
    session.execute(
        delete(Relation).where(
            Relation.source_instrument_id == new_instrument_id,
            Relation.relation_type == "SUPERSEDES",
        )
    )
    repeal = next((p for p in new.provisions if _REPEAL.search(p.text)), None)
    session.add(
        Relation(
            relation_type="SUPERSEDES",
            source_instrument_id=new_instrument_id,
            target_instrument_id=old_instrument_id,
            effective_on=new.issued_on,
            effective_basis="inferred" if new.issued_on else None,
            evidence_text=f"{repeal.path}: {repeal.text}" if repeal else "corpus/documents.csv",
            evidence_source_file_id=_file_ids(session, [new.doc_key]).get(new.doc_key),
            extraction_method="manual",
        )
    )
    session.flush()


def load_references(session: Session, instrument_id: int) -> ReferenceLoadResult:
    """REFERS_TO links from the stored wordings of one instrument. Call after load_versions.

    effective_on is the first day of the wording that makes the reference, so a link lives
    exactly as long as that wording.
    """
    session.execute(
        delete(Relation).where(
            Relation.source_instrument_id == instrument_id,
            Relation.relation_type == "REFERS_TO",
        )
    )
    ids = {
        path: pid
        for path, pid in session.execute(
            select(Provision.path, Provision.id)
            .where(Provision.instrument_id == instrument_id)
            .order_by(Provision.ordinal, Provision.path)
        )
    }
    result = ReferenceLoadResult()
    rows = []
    for path, version in session.execute(
        select(Provision.path, ProvisionVersion)
        .join(ProvisionVersion, ProvisionVersion.provision_id == Provision.id)
        .where(Provision.instrument_id == instrument_id)
        .order_by(Provision.ordinal, Provision.path, ProvisionVersion.id)
    ):
        period = version.valid_period
        current = period.upper is None
        scan = find_references(path, version.text, list(ids))
        result.unresolved += [f"{path}: {words}" for words in scan.unresolved]
        for ref in scan.found:
            result.unsure += not current
            rows.append(
                {
                    "relation_type": "REFERS_TO",
                    "source_instrument_id": instrument_id,
                    "source_provision_id": ids[path],
                    "target_instrument_id": instrument_id,
                    "target_provision_id": ids[ref.target_path],
                    "effective_on": period.lower,
                    "effective_basis": version.valid_from_basis,
                    "evidence_text": ref.evidence,
                    "evidence_source_file_id": version.source_file_id,
                    "extraction_method": "text_regex",
                    "confidence": CURRENT_WORDING if current else REPLACED_WORDING,
                }
            )
    if rows:
        session.execute(insert(Relation).values(rows))
    result.written = len(rows)
    return result
