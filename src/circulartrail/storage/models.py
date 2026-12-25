"""SQLAlchemy models for the clause-version store.

Five tables (see docs/ARCHITECTURE_DECISIONS.md, ADR-001):

- instruments:        a regulation as a legal object (e.g. KYC Master Direction 2016)
- source_files:       one saved file from corpus/manifest.csv
- provisions:         a stable paragraph identity, e.g. "63(9)"
- provision_versions: the wording of a provision during one half-open date range
- relations:          AMENDS / SUPERSEDES / WITHDRAWS / REFERS_TO / EQUIVALENT_TO links

Correctness rules live in the database as constraints, so every writer obeys them.
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import CHAR, DATERANGE, ExcludeConstraint, Range
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names, so Alembic migrations are stable and readable.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# GOI: Gazette notifications of the Government of India (PML Rules amendments) that RBI
# footnotes cite as the source of a change.
REGULATORS = ("RBI", "SEBI", "GOI")
INSTRUMENT_TYPES = (
    "master_direction",
    "direction",
    "circular",
    "amendment",
    "gazette_notification",
)
DATE_BASES = ("explicit", "inferred", "uncertain")
RELATION_TYPES = ("AMENDS", "SUPERSEDES", "WITHDRAWS", "REFERS_TO", "EQUIVALENT_TO")
# What an AMENDS/WITHDRAWS edge did to the target clause. Phase 1.4 treats them differently:
# an inserted clause had no earlier version; an amended one did; a deleted one stops.
CHANGE_KINDS = ("amended", "inserted", "deleted")
EXTRACTION_METHODS = ("footnote_regex", "text_regex", "text_similarity", "llm", "manual")
NO_SELF_LINK = (
    "source_instrument_id <> target_instrument_id OR (relation_type = 'REFERS_TO' "
    "AND source_provision_id IS NOT NULL AND target_provision_id IS NOT NULL "
    "AND source_provision_id <> target_provision_id)"
)


def _in(column: str, values: tuple[str, ...]) -> str:
    """Build the SQL text for a CHECK (column IN (...)) constraint."""
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (
        CheckConstraint(_in("regulator", REGULATORS), name="regulator"),
        CheckConstraint(_in("instrument_type", INSTRUMENT_TYPES), name="instrument_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instrument_key: Mapped[str] = mapped_column(String(100), unique=True)
    regulator: Mapped[str] = mapped_column(String(10))
    instrument_type: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(Text)
    reference_no: Mapped[str | None] = mapped_column(Text)
    issued_on: Mapped[date | None] = mapped_column(Date)
    # The Id in an RBI notification URL (NotificationUser.aspx?Id=12497). One circular found
    # through a footnote link and the same circular saved as a page become one row.
    rbi_id: Mapped[int | None] = mapped_column(Integer, unique=True)


class SourceFile(Base):
    __tablename__ = "source_files"
    __table_args__ = (CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_hex"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    doc_key: Mapped[str] = mapped_column(String(100), unique=True)
    source_url: Mapped[str] = mapped_column(Text)
    saved_as: Mapped[str] = mapped_column(Text)
    # Same bytes are never ingested twice: the basis of idempotent ingestion.
    sha256: Mapped[str] = mapped_column(CHAR(64), unique=True)
    retrieved_on: Mapped[date] = mapped_column(Date)
    updated_as_on: Mapped[date | None] = mapped_column(Date)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Provision(Base):
    __tablename__ = "provisions"
    __table_args__ = (
        UniqueConstraint("instrument_id", "path"),
        Index("ix_provisions_instrument_id_ordinal", "instrument_id", "ordinal"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    path: Mapped[str] = mapped_column(String(64))  # e.g. "63(9)", "Annex I/3"
    heading: Mapped[str | None] = mapped_column(Text)
    # Position in the instrument's current consolidated text. Paths are labels, not sort keys:
    # as text "10" < "2", and "5A", "33B", "Annex I/3" defeat any simple natural sort.
    # Not unique on purpose: a re-parse can shift positions, and a provision that disappears
    # from a newer page keeps its old ordinal until 1.4 marks it withdrawn.
    ordinal: Mapped[int] = mapped_column(Integer)


class ProvisionVersion(Base):
    __tablename__ = "provision_versions"
    __table_args__ = (
        CheckConstraint(_in("valid_from_basis", DATE_BASES), name="valid_from_basis"),
        CheckConstraint("text_sha256 ~ '^[0-9a-f]{64}$'", name="text_sha256_hex"),
        # A version must have a real start date; an open upper bound means "still in force".
        CheckConstraint(
            "NOT isempty(valid_period) AND NOT lower_inf(valid_period)", name="valid_period_start"
        ),
        # The central rule: no two versions of one provision are valid on the same day.
        ExcludeConstraint(
            ("provision_id", "="),
            ("valid_period", "&&"),
            name="ex_provision_versions_no_overlap",
            using="gist",
        ),
        Index("ix_provision_versions_valid_period", "valid_period", postgresql_using="gist"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    provision_id: Mapped[int] = mapped_column(ForeignKey("provisions.id"))
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(CHAR(64))
    # Half-open [valid_from, valid_to): valid on valid_from, not on valid_to.
    valid_period: Mapped[Range[date]] = mapped_column(DATERANGE)
    valid_from_basis: Mapped[str] = mapped_column(String(16))
    source_file_id: Mapped[int] = mapped_column(ForeignKey("source_files.id"))
    # Transaction time: when CircularTrail recorded this row (not when the rule applied).
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Relation(Base):
    """A directed link: the source document acts on the target document (or one of its clauses)."""

    __tablename__ = "relations"
    __table_args__ = (
        CheckConstraint(_in("relation_type", RELATION_TYPES), name="relation_type"),
        CheckConstraint(_in("extraction_method", EXTRACTION_METHODS), name="extraction_method"),
        CheckConstraint(
            f"effective_basis IS NULL OR {_in('effective_basis', DATE_BASES)}",
            name="effective_basis",
        ),
        CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence"),
        CheckConstraint(
            f"change_kind IS NULL OR {_in('change_kind', CHANGE_KINDS)}", name="change_kind"
        ),
        # An instrument never amends itself, but its clauses do refer to each other. Longer
        # cycles are handled by the CYCLE clause in queries.amendment_chain, because a CHECK
        # can only see one row.
        CheckConstraint(NO_SELF_LINK, name="no_self_link"),
        # Re-running extraction must not duplicate edges. NULLS NOT DISTINCT makes two
        # document-level edges (target_provision_id NULL) count as duplicates too.
        UniqueConstraint(
            "relation_type",
            "source_instrument_id",
            "source_provision_id",
            "target_instrument_id",
            "target_provision_id",
            "effective_on",
            name="uq_relations_edge",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    relation_type: Mapped[str] = mapped_column(String(16))
    source_instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    source_provision_id: Mapped[int | None] = mapped_column(ForeignKey("provisions.id"))
    target_instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), index=True)
    # NULL means a document-level relation; filled means it acts on one clause.
    target_provision_id: Mapped[int | None] = mapped_column(ForeignKey("provisions.id"))
    effective_on: Mapped[date | None] = mapped_column(Date)
    change_kind: Mapped[str | None] = mapped_column(String(16))
    effective_basis: Mapped[str | None] = mapped_column(String(16))
    evidence_text: Mapped[str] = mapped_column(Text)
    evidence_source_file_id: Mapped[int | None] = mapped_column(ForeignKey("source_files.id"))
    extraction_method: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float | None] = mapped_column(Float)
    verified: Mapped[bool] = mapped_column(default=False, server_default="false")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
