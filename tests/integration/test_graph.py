"""Phase 4 on a real PostgreSQL: storing links and following them."""

from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_versions_load import REC_111, entry, page, prov

from circulartrail.graph.trail import ClauseTrail, resolve
from circulartrail.ingestion.load import (
    load_document,
    load_equivalences,
    load_references,
    load_relations,
    load_supersession,
    load_versions,
)
from circulartrail.ingestion.models import ParsedFootnote
from circulartrail.storage.models import Relation
from circulartrail.storage.queries import amendment_chain, linked_clauses, references

pytestmark = pytest.mark.integration

OLD, NEW = "rbi-md-old", "rbi-nbfc-new"
RECORDS = "Every RE shall keep records of all transactions for a period of five years at least."
D2016, D2023, D2025 = date(2016, 2, 25), date(2023, 4, 28), date(2025, 11, 28)


@pytest.fixture
def loaded(session: Session) -> Session:
    """Two directions: `new` replaced `old`, and clause 7 of `new` is clause 5 of `old`."""
    old = page(
        "old",
        [
            prov("1", 1, "Accounts are opened as per paragraph 5 and paragraph 6."),
            prov("5", 2, RECORDS, ["1"]),
            prov("6", 3, "Video calls follow paragraph 1.", ["2"]),
        ],
        [
            ParsedFootnote(
                number="1",
                text=f"{REC_111}. Before amendment it read as: Keep them, see paragraph 1.",
            ),
            ParsedFootnote(number="2", text=REC_111.replace("Amended", "Inserted")),
        ],
        D2016,
    )
    new = page(
        "new",
        [
            prov("7", 1, RECORDS.replace("RE", "NBFC")),
            prov("8", 2, "With the issue of these Directions, the old ones stand repealed."),
        ],
        [],
        D2025,
    )
    ids = []
    for doc, key, kind in ((old, OLD, "master_direction"), (new, NEW, "direction")):
        e = entry(doc.doc_key, key, kind=kind)
        ids.append(load_document(session, doc, e).instrument_id)
        load_relations(session, doc, e, ids[-1])
        load_versions(session, doc, ids[-1], [])
    load_equivalences(session, new, ids[1], old, ids[0])
    for _ in range(2):  # loading again must not add rows
        load_supersession(session, new, ids[1], ids[0])
        for i in ids:
            load_references(session, i)
    return session


def test_links_are_stored_once(loaded: Session) -> None:
    def count(kind: str) -> int | None:
        return loaded.scalar(
            select(func.count()).select_from(Relation).where(Relation.relation_type == kind)
        )

    assert count("SUPERSEDES") == 1
    repeal = loaded.scalars(select(Relation).where(Relation.relation_type == "SUPERSEDES")).one()
    assert repeal.evidence_text.startswith("8: With the issue") and repeal.effective_on == D2025
    assert references(loaded)[OLD, "1", D2016] == ("5", "6")
    assert references(loaded)[OLD, "6", D2023] == ("1",)


def test_a_link_from_a_replaced_wording_is_marked_as_unsure(loaded: Session) -> None:
    rows = loaded.scalars(select(Relation).where(Relation.relation_type == "REFERS_TO")).all()
    by_start = {(r.effective_on, r.confidence) for r in rows}
    assert (OLD, "5", D2016) not in references(loaded)
    assert (D2016, 1.0) in by_start and (D2023, 1.0) in by_start


def test_following_references_stops_at_a_cycle_and_respects_the_day(loaded: Session) -> None:
    assert linked_clauses(loaded, OLD, "1", date(2024, 1, 1), hops=5) == [("5", 1), ("6", 1)]
    assert linked_clauses(loaded, OLD, "6", date(2024, 1, 1), hops=1) == [("1", 1)]
    assert linked_clauses(loaded, OLD, "6", date(2024, 1, 1), hops=2) == [("1", 1), ("5", 2)]
    # Clause 6 did not exist yet in 2020.
    assert ("6", 1) not in linked_clauses(loaded, OLD, "1", date(2020, 1, 1))


def test_a_clause_cannot_point_at_itself(loaded: Session) -> None:
    link = loaded.scalars(select(Relation).where(Relation.relation_type == "REFERS_TO")).first()
    assert link is not None
    link.target_provision_id = link.source_provision_id
    with pytest.raises(IntegrityError, match="no_self_link"):
        loaded.flush()


def test_the_trail_crosses_the_replacement(loaded: Session) -> None:
    def on(key: str, path: str, day: date) -> ClauseTrail:
        return resolve(loaded, key, path, day)

    now = on(NEW, "7", date(2026, 1, 1))
    assert now.status == "in_force" and now.has_predecessor
    assert [(c.instrument_key, c.path) for c in now.older] == [(OLD, "5")]
    assert now.last_change and now.last_change.effective_on == D2023

    replaced = on(OLD, "5", date(2026, 1, 1))
    assert (replaced.status, replaced.replaced_by, replaced.version) == ("replaced", NEW, None)
    assert [c.path for c in replaced.newer] == ["7"]
    assert on(NEW, "7", date(2024, 1, 1)).status == "not_yet"
    assert on(OLD, "6", date(2020, 1, 1)).status == "not_yet"  # inserted in 2023
    assert on(OLD, "6", D2023).status == "in_force"
    with pytest.raises(LookupError, match="no clause 99"):
        on(OLD, "99", D2023)


def test_the_chain_of_a_document_includes_its_replacement(loaded: Session) -> None:
    sources = {c.source_key for c in amendment_chain(loaded, OLD)}
    assert NEW in sources and "rbi-circ-dor-aml-rec-111-2023-24" in sources
