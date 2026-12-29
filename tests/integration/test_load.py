"""Loader tests: idempotency, roles, and the corpus integrity checks."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from circulartrail.ingestion.corpus import (
    CorpusEntry,
    CorpusError,
    read_corpus,
    sha256_of,
    verify_file,
)
from circulartrail.ingestion.load import load_document
from circulartrail.ingestion.parse import parse_file
from circulartrail.storage.models import Instrument, Provision, SourceFile

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rbi"


def entry(
    doc_key: str, fixture: str, role: str = "current", key: str = "rbi-sample"
) -> CorpusEntry:
    path = FIXTURES / fixture
    return CorpusEntry(
        doc_key=doc_key,
        source_url=f"https://example.invalid/{doc_key}",
        saved_as=path,
        retrieved_on=date(2026, 12, 20),
        sha256=sha256_of(path),
        instrument_key=key,
        regulator="RBI",
        instrument_type="master_direction",
        role=role,  # type: ignore[arg-type]
    )


def counts(session: Session) -> tuple[int, int, int]:
    return (
        session.scalar(select(func.count()).select_from(Instrument)) or 0,
        session.scalar(select(func.count()).select_from(SourceFile)) or 0,
        session.scalar(select(func.count()).select_from(Provision)) or 0,
    )


def test_load_writes_instrument_file_and_provisions(session: Session) -> None:
    e = entry("old", "old_style.html")
    doc = parse_file(e.saved_as, e.doc_key)
    result = load_document(session, doc, e)
    assert result.source_file_created
    assert result.provisions_upserted == len(doc.provisions)
    assert counts(session) == (1, 1, len(doc.provisions))
    inst = session.get(Instrument, result.instrument_id)
    assert inst is not None and inst.title == "Master Direction - Sample Direction, 2016"


def test_loading_twice_changes_nothing(session: Session) -> None:
    e = entry("old", "old_style.html")
    doc = parse_file(e.saved_as, e.doc_key)
    load_document(session, doc, e)
    before = counts(session)
    again = load_document(session, doc, e)
    assert not again.source_file_created
    assert counts(session) == before


def test_ordinal_is_stored_in_document_order(session: Session) -> None:
    e = entry("old", "old_style.html")
    load_document(session, parse_file(e.saved_as, e.doc_key), e)
    paths = session.scalars(select(Provision.path).order_by(Provision.ordinal)).all()
    assert paths.index("5") < paths.index("5A") < paths.index("10") < paths.index("Annex I")


def test_snapshot_records_the_file_but_creates_no_provisions(session: Session) -> None:
    e = entry("old-2018", "old_style.html", role="snapshot")
    result = load_document(session, parse_file(e.saved_as, e.doc_key), e)
    assert result.provisions_upserted == 0
    assert counts(session) == (1, 1, 0)


def test_same_doc_key_with_different_bytes_is_refused(session: Session) -> None:
    e = entry("old", "old_style.html")
    load_document(session, parse_file(e.saved_as, e.doc_key), e)
    other = parse_file(FIXTURES / "new_style.html", "old")
    with pytest.raises(CorpusError, match="different bytes"):
        load_document(session, other, e)


def test_read_corpus_joins_manifest_and_documents(tmp_path: Path) -> None:
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "manifest.csv").write_text(
        "doc_key,source_url,saved_as,retrieved_on,sha256,notes\n"
        "a,https://x.invalid/a,data/raw/rbi/a.html,2026-12-20,ABC,\n",
        encoding="utf-8",
    )
    (tmp_path / "corpus" / "documents.csv").write_text(
        "doc_key,instrument_key,regulator,instrument_type,role\na,rbi-a,RBI,direction,current\n",
        encoding="utf-8",
    )
    got = read_corpus(tmp_path)["a"]
    assert got.saved_as == tmp_path / "data/raw/rbi/a.html"
    assert got.sha256 == "abc" and got.role == "current"


def test_mismatched_corpus_files_are_an_error(tmp_path: Path) -> None:
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "manifest.csv").write_text(
        "doc_key,source_url,saved_as,retrieved_on,sha256,notes\n", encoding="utf-8"
    )
    (tmp_path / "corpus" / "documents.csv").write_text(
        "doc_key,instrument_key,regulator,instrument_type,role\nb,rbi-b,RBI,direction,current\n",
        encoding="utf-8",
    )
    with pytest.raises(CorpusError, match="only one of"):
        read_corpus(tmp_path)


def test_changed_file_fails_the_sha256_check(tmp_path: Path) -> None:
    page = tmp_path / "page.html"
    page.write_text("original", encoding="utf-8")
    e = CorpusEntry(
        "p", "u", page, date(2026, 12, 20), sha256_of(page), "k", "RBI", "direction", "current"
    )
    page.write_text("edited", encoding="utf-8")
    with pytest.raises(CorpusError, match="sha256 mismatch"):
        verify_file(e)
