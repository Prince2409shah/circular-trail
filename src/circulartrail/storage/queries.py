"""Read queries over the clause-version store, written as plain SQL on purpose.

Plain SQL keeps the temporal logic visible and easy to explain; the ORM is used for writes.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

_AS_OF_SQL = text(
    """
    SELECT p.path, v.text, lower(v.valid_period) AS valid_from,
           upper(v.valid_period) AS valid_to, v.valid_from_basis
    FROM provision_versions AS v
    JOIN provisions  AS p ON p.id = v.provision_id
    JOIN instruments AS i ON i.id = p.instrument_id
    WHERE i.instrument_key = :instrument_key
      AND v.valid_period @> CAST(:as_of AS date)
    ORDER BY p.ordinal, p.path
    """
)

# source = the amending document, target = the document being changed.
# CYCLE (PostgreSQL 14+) marks a row whose source_instrument_id already appeared on its own
# path, so a bad extraction like A amends B, B amends A cannot loop forever.
# depth < 20 stays as a backstop.
_CHAIN_SQL = text(
    """
    WITH RECURSIVE chain (source_instrument_id, target_instrument_id, effective_on, depth) AS (
        SELECT r.source_instrument_id, r.target_instrument_id, r.effective_on, 1
        FROM relations AS r
        JOIN instruments AS i ON i.id = r.target_instrument_id
        WHERE i.instrument_key = :instrument_key
          AND r.relation_type IN ('AMENDS', 'SUPERSEDES')
      UNION ALL
        SELECT r.source_instrument_id, r.target_instrument_id, r.effective_on, c.depth + 1
        FROM relations AS r
        JOIN chain AS c ON r.target_instrument_id = c.source_instrument_id
        WHERE r.relation_type IN ('AMENDS', 'SUPERSEDES')
          AND c.depth < 20
    ) CYCLE source_instrument_id SET is_cycle USING visited
    SELECT s.instrument_key AS source_key, t.instrument_key AS target_key,
           c.effective_on, c.depth
    FROM chain AS c
    JOIN instruments AS s ON s.id = c.source_instrument_id
    JOIN instruments AS t ON t.id = c.target_instrument_id
    WHERE NOT c.is_cycle
    ORDER BY c.depth, c.effective_on NULLS LAST, s.instrument_key
    """
)


# Amendment circulars are left out: they are instructions ("insert after 63(9)..."), and their
# effect is already part of the amended clause's own versions.
_CLAUSE_HISTORY_SQL = text(
    """
    SELECT i.instrument_key, p.path, p.heading, v.text,
           lower(v.valid_period) AS valid_from, upper(v.valid_period) AS valid_to
    FROM provision_versions AS v
    JOIN provisions  AS p ON p.id = v.provision_id
    JOIN instruments AS i ON i.id = p.instrument_id
    WHERE i.instrument_type IN ('master_direction', 'direction')
    ORDER BY i.instrument_key, p.ordinal, p.path, lower(v.valid_period)
    """
)

_ISSUED_ON_SQL = text("SELECT instrument_key, issued_on FROM instruments")


@dataclass(frozen=True)
class ProvisionAsOf:
    path: str
    text: str
    valid_from: date
    valid_to: date | None  # None = still in force
    valid_from_basis: str


@dataclass(frozen=True)
class ClauseVersion:
    """One dated wording of one clause, with everything retrieval needs."""

    instrument_key: str
    path: str
    heading: str | None
    text: str
    valid_from: date
    valid_to: date | None  # None = still in force


@dataclass(frozen=True)
class ChainLink:
    source_key: str
    target_key: str
    effective_on: date | None
    depth: int


def provisions_as_of(session: Session, instrument_key: str, as_of: date) -> list[ProvisionAsOf]:
    """Return the wording of every provision of an instrument that was valid on `as_of`.

    The exclusion constraint guarantees at most one row per provision.
    """
    rows = session.execute(_AS_OF_SQL, {"instrument_key": instrument_key, "as_of": as_of})
    return [ProvisionAsOf(*row) for row in rows]


def clause_history(session: Session) -> list[ClauseVersion]:
    """Return every version of every clause of every direction, oldest first per clause."""
    return [ClauseVersion(*row) for row in session.execute(_CLAUSE_HISTORY_SQL)]


def issue_dates(session: Session) -> dict[str, date | None]:
    return {key: issued_on for key, issued_on in session.execute(_ISSUED_ON_SQL)}


def amendment_chain(session: Session, instrument_key: str) -> list[ChainLink]:
    """Return every instrument that amended or superseded `instrument_key`, directly or not."""
    rows = session.execute(_CHAIN_SQL, {"instrument_key": instrument_key})
    return [ChainLink(*row) for row in rows]


# One md5 per table over natural keys and content (not ids or timestamps), so two databases,
# or one database before and after a re-run, can be compared: equal fingerprints = same data.
_FINGERPRINT_SQL = {
    "instruments": """
        SELECT count(*), md5(coalesce(string_agg(concat_ws('|', instrument_key, regulator,
               instrument_type, title, reference_no, issued_on, rbi_id), E'\\n'
               ORDER BY instrument_key), ''))
        FROM instruments""",
    "source_files": """
        SELECT count(*), md5(coalesce(string_agg(concat_ws('|', doc_key, sha256,
               updated_as_on), E'\\n' ORDER BY doc_key), ''))
        FROM source_files""",
    "provisions": """
        SELECT count(*), md5(coalesce(string_agg(concat_ws('|', i.instrument_key, p.path,
               p.heading, p.ordinal), E'\\n' ORDER BY i.instrument_key, p.path), ''))
        FROM provisions p JOIN instruments i ON i.id = p.instrument_id""",
    "provision_versions": """
        SELECT count(*), md5(coalesce(string_agg(concat_ws('|', i.instrument_key, p.path,
               v.text_sha256, v.valid_period, v.valid_from_basis, f.doc_key), E'\\n'
               ORDER BY i.instrument_key, p.path, lower(v.valid_period)), ''))
        FROM provision_versions v
        JOIN provisions p ON p.id = v.provision_id
        JOIN instruments i ON i.id = p.instrument_id
        JOIN source_files f ON f.id = v.source_file_id""",
    "relations": """
        SELECT count(*), md5(coalesce(string_agg(x.line, E'\\n' ORDER BY x.line), ''))
        FROM (
            SELECT concat_ws('|', r.relation_type, s.instrument_key, sp.path, t.instrument_key,
                   tp.path, r.change_kind, r.effective_on, r.effective_basis, r.evidence_text,
                   r.extraction_method, r.confidence) AS line
            FROM relations r
            JOIN instruments s ON s.id = r.source_instrument_id
            JOIN instruments t ON t.id = r.target_instrument_id
            LEFT JOIN provisions sp ON sp.id = r.source_provision_id
            LEFT JOIN provisions tp ON tp.id = r.target_provision_id
        ) AS x""",
}


def fingerprint(session: Session) -> dict[str, tuple[int, str]]:
    """{table: (row count, md5 of its content)}."""
    out: dict[str, tuple[int, str]] = {}
    for table, sql in _FINGERPRINT_SQL.items():
        count, digest = session.execute(text(sql)).one()
        out[table] = (int(count), str(digest))
    return out
