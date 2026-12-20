"""Write a ParsedDocument to disk (JSON) and to the database.

Idempotent by design: running it twice on the same file leaves the same rows.
- instruments: upsert on instrument_key
- source_files: insert once per doc_key; the same doc_key with different bytes is an error
- provisions: upsert on (instrument_id, path), only for role=current pages
"""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from circulartrail.ingestion.corpus import CorpusEntry, CorpusError
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.storage.models import Instrument, Provision, SourceFile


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
    source_file_id, created = _ensure_source_file(session, doc, entry, instrument_id)
    upserted = _upsert_provisions(session, doc, instrument_id) if entry.role == "current" else 0
    return LoadResult(instrument_id, source_file_id, created, upserted)
