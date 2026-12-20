"""The schema's rules, proven against a real PostgreSQL. Run with: uv run pytest -m integration"""

import hashlib
from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from circulartrail.storage.models import (
    Instrument,
    Provision,
    ProvisionVersion,
    Relation,
    SourceFile,
)
from circulartrail.storage.queries import amendment_chain, provisions_as_of

pytestmark = pytest.mark.integration


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def add_instrument(session: Session, key: str, kind: str = "master_direction") -> Instrument:
    inst = Instrument(instrument_key=key, regulator="RBI", instrument_type=kind, title=key)
    session.add(inst)
    session.flush()
    return inst


def add_file(session: Session, inst: Instrument, doc_key: str) -> SourceFile:
    f = SourceFile(
        instrument_id=inst.id,
        doc_key=doc_key,
        source_url=f"https://example.invalid/{doc_key}",
        saved_as=f"data/raw/rbi/{doc_key}.html",
        sha256=sha(doc_key),
        retrieved_on=date(2026, 12, 20),
    )
    session.add(f)
    session.flush()
    return f


def add_version(
    session: Session,
    provision: Provision,
    source: SourceFile,
    wording: str,
    start: date,
    end: date | None,
) -> ProvisionVersion:
    v = ProvisionVersion(
        provision_id=provision.id,
        text=wording,
        text_sha256=sha(wording),
        valid_period=Range(start, end, bounds="[)"),
        valid_from_basis="explicit",
        source_file_id=source.id,
    )
    session.add(v)
    session.flush()
    return v


def add_edge(session: Session, source: Instrument, target: Instrument, on: date) -> Relation:
    r = Relation(
        relation_type="AMENDS",
        source_instrument_id=source.id,
        target_instrument_id=target.id,
        effective_on=on,
        evidence_text="test evidence",
        extraction_method="manual",
    )
    session.add(r)
    session.flush()
    return r


@pytest.fixture
def paragraph(session: Session) -> tuple[Instrument, Provision, SourceFile]:
    md = add_instrument(session, "rbi-md-kyc-2016")
    f = add_file(session, md, "md-kyc-2016-current")
    p = Provision(instrument_id=md.id, path="38(b)", ordinal=1)
    session.add(p)
    session.flush()
    return md, p, f


# --- migration -----------------------------------------------------------------------------


def test_migration_creates_all_tables(session: Session) -> None:
    tables = set(inspect(session.connection()).get_table_names())
    expected = {"instruments", "source_files", "provisions", "provision_versions", "relations"}
    assert expected <= tables


def test_migration_head_is_0003(alembic_cfg: Config) -> None:
    script = ScriptDirectory.from_config(alembic_cfg)
    assert script.get_current_head() == "0003"


def test_downgrade_then_upgrade_round_trip(alembic_cfg: Config) -> None:
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")


# --- validity intervals --------------------------------------------------------------------


def test_overlapping_versions_are_rejected(
    session: Session, paragraph: tuple[Instrument, Provision, SourceFile]
) -> None:
    _, p, f = paragraph
    add_version(session, p, f, "old wording", date(2020, 1, 9), date(2023, 4, 28))
    with pytest.raises(IntegrityError, match="ex_provision_versions_no_overlap"):
        add_version(session, p, f, "new wording", date(2023, 4, 27), None)


def test_touching_versions_are_accepted(
    session: Session, paragraph: tuple[Instrument, Provision, SourceFile]
) -> None:
    _, p, f = paragraph
    add_version(session, p, f, "old wording", date(2020, 1, 9), date(2023, 4, 28))
    add_version(session, p, f, "new wording", date(2023, 4, 28), None)


def test_close_old_version_then_insert_new(
    session: Session, paragraph: tuple[Instrument, Provision, SourceFile]
) -> None:
    """The amendment workflow: shorten the open version first, then add the new one."""
    _, p, f = paragraph
    old = add_version(session, p, f, "old wording", date(2020, 1, 9), None)
    # Wrong order: the open range still covers 2023, so the new version overlaps it.
    with pytest.raises(IntegrityError), session.begin_nested():
        add_version(session, p, f, "new wording", date(2023, 4, 28), None)
    old.valid_period = Range(date(2020, 1, 9), date(2023, 4, 28), bounds="[)")
    session.flush()
    add_version(session, p, f, "new wording", date(2023, 4, 28), None)


def test_version_needs_a_start_date(
    session: Session, paragraph: tuple[Instrument, Provision, SourceFile]
) -> None:
    _, p, f = paragraph
    with pytest.raises(IntegrityError, match="valid_period_start"):
        add_version(session, p, f, "wording", None, date(2023, 4, 28))  # type: ignore[arg-type]


def test_as_of_returns_the_version_valid_on_that_date(
    session: Session, paragraph: tuple[Instrument, Provision, SourceFile]
) -> None:
    _, p, f = paragraph
    add_version(session, p, f, "old wording", date(2020, 1, 9), date(2023, 4, 28))
    add_version(session, p, f, "new wording", date(2023, 4, 28), None)

    def wording_on(day: date) -> list[str]:
        return [row.text for row in provisions_as_of(session, "rbi-md-kyc-2016", day)]

    assert wording_on(date(2019, 12, 31)) == []  # before the paragraph existed
    assert wording_on(date(2023, 4, 27)) == ["old wording"]
    assert wording_on(date(2023, 4, 28)) == ["new wording"]  # half-open: change day is new
    assert wording_on(date(2026, 12, 20)) == ["new wording"]
    latest = provisions_as_of(session, "rbi-md-kyc-2016", date(2026, 12, 20))[0]
    assert latest.valid_to is None  # still in force


# --- idempotency ---------------------------------------------------------------------------


def test_same_file_cannot_be_ingested_twice(session: Session) -> None:
    md = add_instrument(session, "rbi-md-kyc-2016")
    add_file(session, md, "md-kyc-2016-current")
    duplicate = SourceFile(
        instrument_id=md.id,
        doc_key="another-name-same-bytes",
        source_url="https://example.invalid/x",
        saved_as="x.html",
        sha256=sha("md-kyc-2016-current"),
        retrieved_on=date(2026, 12, 20),
    )
    session.add(duplicate)
    with pytest.raises(IntegrityError, match="uq_source_files_sha256"):
        session.flush()


def test_duplicate_document_level_edge_is_rejected(session: Session) -> None:
    """NULLS NOT DISTINCT: two edges with NULL provisions still count as the same edge."""
    md = add_instrument(session, "rbi-md-kyc-2016")
    amend = add_instrument(session, "rbi-circ-2023-04-28", "circular")
    add_edge(session, amend, md, date(2023, 4, 28))
    with pytest.raises(IntegrityError, match="uq_relations_edge"):
        add_edge(session, amend, md, date(2023, 4, 28))


def test_instrument_cannot_amend_itself(session: Session) -> None:
    md = add_instrument(session, "rbi-md-kyc-2016")
    with pytest.raises(IntegrityError, match="no_self_link"):
        add_edge(session, md, md, date(2023, 4, 28))


def test_unknown_relation_type_is_rejected(session: Session) -> None:
    md = add_instrument(session, "rbi-md-kyc-2016")
    other = add_instrument(session, "rbi-circ-x", "circular")
    session.add(
        Relation(
            relation_type="REPLACES",
            source_instrument_id=other.id,
            target_instrument_id=md.id,
            evidence_text="x",
            extraction_method="manual",
        )
    )
    with pytest.raises(IntegrityError, match="ck_relations_relation_type"):
        session.flush()


# --- amendment chains ----------------------------------------------------------------------


def test_chain_follows_two_levels_in_order(session: Session) -> None:
    md = add_instrument(session, "rbi-md-kyc-2016")
    c1 = add_instrument(session, "rbi-circ-2020-01-09", "circular")
    c2 = add_instrument(session, "rbi-circ-2023-04-28", "circular")
    fix = add_instrument(session, "rbi-circ-2023-10-17", "circular")
    add_edge(session, c2, md, date(2023, 4, 28))
    add_edge(session, c1, md, date(2020, 1, 9))
    add_edge(session, fix, c2, date(2023, 10, 17))  # amends the amending circular

    chain = amendment_chain(session, "rbi-md-kyc-2016")
    assert [(link.source_key, link.depth) for link in chain] == [
        ("rbi-circ-2020-01-09", 1),
        ("rbi-circ-2023-04-28", 1),
        ("rbi-circ-2023-10-17", 2),
    ]


def test_chain_stops_on_a_cycle(session: Session) -> None:
    md = add_instrument(session, "rbi-md-kyc-2016")
    a = add_instrument(session, "rbi-circ-a", "circular")
    b = add_instrument(session, "rbi-circ-b", "circular")
    add_edge(session, a, md, date(2021, 1, 1))
    add_edge(session, b, a, date(2022, 1, 1))
    add_edge(session, a, b, date(2022, 6, 1))  # bad extraction: a and b amend each other

    chain = amendment_chain(session, "rbi-md-kyc-2016")
    depths = [link.depth for link in chain]
    assert max(depths) < 5  # stopped by CYCLE, long before the depth backstop
    assert {link.source_key for link in chain} == {"rbi-circ-a", "rbi-circ-b"}


def test_btree_gist_extension_installed(session: Session) -> None:
    installed = session.execute(
        text("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
    ).scalar()
    assert installed == 1


def test_as_of_returns_document_order_not_text_order(session: Session) -> None:
    """Regression test for the Phase 1.1 bug: ORDER BY path put "10" before "2"."""
    md = add_instrument(session, "rbi-order-test")
    f = add_file(session, md, "order-test")
    for ordinal, path in enumerate(["2", "5A", "10", "Annex I/1"], start=1):
        p = Provision(instrument_id=md.id, path=path, ordinal=ordinal)
        session.add(p)
        session.flush()
        add_version(session, p, f, f"text of {path}", date(2020, 1, 1), None)
    rows = provisions_as_of(session, "rbi-order-test", date(2024, 1, 1))
    assert [r.path for r in rows] == ["2", "5A", "10", "Annex I/1"]


# --- Phase 1.3 additions (migration 0003) --------------------------------------------------


def test_unknown_change_kind_is_rejected(session: Session) -> None:
    md = add_instrument(session, "rbi-md-kyc-2016")
    other = add_instrument(session, "rbi-circ-x", "circular")
    session.add(
        Relation(
            relation_type="AMENDS",
            change_kind="rewritten",
            source_instrument_id=other.id,
            target_instrument_id=md.id,
            evidence_text="x",
            extraction_method="footnote_regex",
        )
    )
    with pytest.raises(IntegrityError, match="ck_relations_change_kind"):
        session.flush()


def test_gazette_notification_from_goi_is_accepted(session: Session) -> None:
    session.add(
        Instrument(
            instrument_key="goi-gsr-538e",
            regulator="GOI",
            instrument_type="gazette_notification",
            title="G.S.R. 538(E)",
        )
    )
    session.flush()


def test_rbi_id_is_unique(session: Session) -> None:
    a = add_instrument(session, "rbi-circ-a", "circular")
    a.rbi_id = 12497
    session.flush()
    b = add_instrument(session, "rbi-circ-b", "circular")
    b.rbi_id = 12497
    with pytest.raises(IntegrityError, match="uq_instruments_rbi_id"):
        session.flush()
