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

# A link lives exactly as long as the wording that makes it, so (clause, first day) names both.
# Links from replaced wordings are left out: they use the paragraph numbers of their own time.
_REFERENCES_SQL = text(
    """
    SELECT i.instrument_key, s.path, r.effective_on, t.path AS target_path
    FROM relations AS r
    JOIN instruments AS i ON i.id = r.source_instrument_id
    JOIN provisions  AS s ON s.id = r.source_provision_id
    JOIN provisions  AS t ON t.id = r.target_provision_id
    WHERE r.relation_type = 'REFERS_TO' AND r.confidence = 1
    ORDER BY i.instrument_key, s.ordinal, s.path, r.effective_on, t.ordinal, t.path
    """
)

_ISSUED_ON_SQL = text("SELECT instrument_key, issued_on FROM instruments")

_SAME_RULE_SQL = text(
    """
    SELECT si.instrument_key, sp.path, ti.instrument_key, tp.path
    FROM relations AS r
    JOIN provisions  AS sp ON sp.id = r.source_provision_id
    JOIN instruments AS si ON si.id = sp.instrument_id
    JOIN provisions  AS tp ON tp.id = r.target_provision_id
    JOIN instruments AS ti ON ti.id = tp.instrument_id
    WHERE r.relation_type = 'EQUIVALENT_TO'
    ORDER BY sp.ordinal, sp.path, tp.ordinal, tp.path
    """
)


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


def references(session: Session) -> dict[tuple[str, str, date], tuple[str, ...]]:
    """(instrument, clause, first day of its wording) -> the clauses that wording points to."""
    out: dict[tuple[str, str, date], tuple[str, ...]] = {}
    for key, path, start, target in session.execute(_REFERENCES_SQL):
        out[key, path, start] = (*out.get((key, path, start), ()), target)
    return out


def same_rule_pairs(session: Session) -> list[tuple[tuple[str, str], tuple[str, str]]]:
    """Clauses that state the same rule in the old and the new direction: (key, path) twice."""
    return [((a, b), (c, d)) for a, b, c, d in session.execute(_SAME_RULE_SQL)]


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


# --- Phase 4: following links from one clause ----------------------------------------------

# EQUIVALENT_TO points from the clause of a new direction to its counterpart in the old one.
# Walking only one way keeps other new clauses that share the same old clause out.
_COUNTERPARTS_SQL = {
    direction: text(
        f"""
        WITH RECURSIVE walk (id, step, confidence) AS (
            SELECT p.id, 0, CAST(1 AS double precision)
            FROM provisions AS p JOIN instruments AS i ON i.id = p.instrument_id
            WHERE i.instrument_key = :instrument_key AND p.path = :path
          UNION ALL
            SELECT r.{there}, w.step + 1, w.confidence * coalesce(r.confidence, 1)
            FROM walk AS w JOIN relations AS r ON r.{here} = w.id
            WHERE r.relation_type = 'EQUIVALENT_TO'
        ) CYCLE id SET is_cycle USING visited
        SELECT i.instrument_key, p.path, w.confidence
        FROM walk AS w
        JOIN provisions AS p ON p.id = w.id
        JOIN instruments AS i ON i.id = p.instrument_id
        WHERE w.step > 0 AND NOT w.is_cycle
        ORDER BY w.step, w.confidence DESC, p.ordinal
        """
    )
    for direction, here, there in (
        ("older", "source_provision_id", "target_provision_id"),
        ("newer", "target_provision_id", "source_provision_id"),
    )
}

_CLAUSE_CHANGES_SQL = text(
    """
    SELECT p.path, r.effective_on, r.change_kind, s.instrument_key, s.title, r.effective_basis,
           r.evidence_text
    FROM relations AS r
    JOIN instruments AS s ON s.id = r.source_instrument_id
    JOIN provisions  AS p ON p.id = r.target_provision_id
    JOIN instruments AS i ON i.id = p.instrument_id
    WHERE r.relation_type IN ('AMENDS', 'WITHDRAWS')
      AND i.instrument_key = :instrument_key AND p.path = ANY(:paths)
    ORDER BY r.effective_on NULLS LAST, p.ordinal, r.id
    """
)

_VERSIONS_SQL = text(
    """
    SELECT i.instrument_key, p.path, p.heading, v.text,
           lower(v.valid_period) AS valid_from, upper(v.valid_period) AS valid_to
    FROM provisions AS p
    JOIN instruments AS i ON i.id = p.instrument_id
    JOIN provision_versions AS v ON v.provision_id = p.id
    WHERE i.instrument_key = :instrument_key AND p.path = :path
    ORDER BY lower(v.valid_period)
    """
)

_REPLACED_SQL = text(
    """
    SELECT i.issued_on, s.instrument_key, r.effective_on, EXISTS (
               SELECT 1 FROM relations AS o
               WHERE o.source_instrument_id = i.id AND o.relation_type = 'SUPERSEDES')
    FROM provisions AS p
    JOIN instruments AS i ON i.id = p.instrument_id
    LEFT JOIN relations AS r ON r.target_instrument_id = i.id AND r.relation_type = 'SUPERSEDES'
    LEFT JOIN instruments AS s ON s.id = r.source_instrument_id
    WHERE i.instrument_key = :instrument_key AND p.path = :path
    ORDER BY r.effective_on
    LIMIT 1
    """
)

# UNION, not UNION ALL, plus CYCLE: clauses may point at each other. Both ends must be in
# force on the day, and a link counts only while the wording that makes it is in force.
_LINKED_SQL = text(
    """
    WITH RECURSIVE live_link AS (
        SELECT r.source_provision_id AS source_id, r.target_provision_id AS target_id
        FROM relations AS r
        JOIN provision_versions AS s ON s.provision_id = r.source_provision_id
             AND lower(s.valid_period) = r.effective_on
             AND s.valid_period @> CAST(:as_of AS date)
        JOIN provision_versions AS t ON t.provision_id = r.target_provision_id
             AND t.valid_period @> CAST(:as_of AS date)
        WHERE r.relation_type = 'REFERS_TO' AND r.confidence = 1
    ), walk (id, step) AS (
        SELECT p.id, 0
        FROM provisions AS p JOIN instruments AS i ON i.id = p.instrument_id
        WHERE i.instrument_key = :instrument_key AND p.path = :path
      UNION
        SELECT l.target_id, w.step + 1
        FROM walk AS w JOIN live_link AS l ON l.source_id = w.id
        WHERE w.step < :hops
    ) CYCLE id SET is_cycle USING visited
    SELECT p.path, min(w.step) AS step
    FROM walk AS w JOIN provisions AS p ON p.id = w.id
    WHERE w.step > 0
    GROUP BY p.id, p.path, p.ordinal
    HAVING p.path <> :path
    ORDER BY step, p.ordinal, p.path
    """
)


@dataclass(frozen=True)
class Counterpart:
    instrument_key: str
    path: str
    confidence: float  # text similarity, 0 to 1


@dataclass(frozen=True)
class ClauseChange:
    """One entry of the amendment trail: which document changed the clause, and when."""

    path: str  # the clause itself, or a parent of it
    effective_on: date | None
    kind: str  # amended, inserted, deleted
    source_key: str
    source_title: str
    basis: str | None  # explicit, inferred, uncertain
    evidence: str


@dataclass(frozen=True)
class Origin:
    issued_on: date | None
    replaced_by: str | None
    replaced_on: date | None
    has_predecessor: bool  # this document itself replaced an older one


def counterparts(session: Session, key: str, path: str, direction: str) -> list[Counterpart]:
    """The same rule in an "older" or "newer" direction, over any number of replacements."""
    rows = session.execute(_COUNTERPARTS_SQL[direction], {"instrument_key": key, "path": path})
    return [Counterpart(*row) for row in rows]


def clause_changes(session: Session, key: str, *paths: str) -> list[ClauseChange]:
    rows = session.execute(_CLAUSE_CHANGES_SQL, {"instrument_key": key, "paths": list(paths)})
    return [ClauseChange(*row) for row in rows]


def clause_versions(session: Session, key: str, path: str) -> list[ClauseVersion]:
    rows = session.execute(_VERSIONS_SQL, {"instrument_key": key, "path": path})
    return [ClauseVersion(*row) for row in rows]


def clause_origin(session: Session, key: str, path: str) -> Origin | None:
    """None = no such clause."""
    row = session.execute(_REPLACED_SQL, {"instrument_key": key, "path": path}).first()
    return Origin(*row) if row else None


def linked_clauses(
    session: Session, key: str, path: str, as_of: date, hops: int = 2
) -> list[tuple[str, int]]:
    """Clauses reached by following references from `path`: (path, number of steps)."""
    rows = session.execute(
        _LINKED_SQL, {"instrument_key": key, "path": path, "as_of": as_of, "hops": hops}
    )
    return [(p, step) for p, step in rows]
