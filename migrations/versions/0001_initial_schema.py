"""Initial schema: instruments, source files, provisions, provision versions, relations.

Also enables btree_gist, which the provision_versions exclusion constraint needs
(one GiST index comparing an integer with = and a daterange with &&).

Revision ID: 0001
Revises:
Create Date: 2026-12-20 11:54:37.376443

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "instruments",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("instrument_key", sa.String(length=100), nullable=False),
        sa.Column("regulator", sa.String(length=10), nullable=False),
        sa.Column("instrument_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("reference_no", sa.Text(), nullable=True),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "instrument_type IN ('master_direction', 'direction', 'circular', 'amendment')",
            name=op.f("ck_instruments_instrument_type"),
        ),
        sa.CheckConstraint("regulator IN ('RBI', 'SEBI')", name=op.f("ck_instruments_regulator")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instruments")),
        sa.UniqueConstraint("instrument_key", name=op.f("uq_instruments_instrument_key")),
    )
    op.create_table(
        "provisions",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("instrument_id", sa.BigInteger(), nullable=False),
        sa.Column("path", sa.String(length=64), nullable=False),
        sa.Column("heading", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_provisions_instrument_id_instruments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provisions")),
        sa.UniqueConstraint("instrument_id", "path", name=op.f("uq_provisions_instrument_id_path")),
    )
    op.create_table(
        "source_files",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("instrument_id", sa.BigInteger(), nullable=False),
        sa.Column("doc_key", sa.String(length=100), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("saved_as", sa.Text(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("retrieved_on", sa.Date(), nullable=False),
        sa.Column("updated_as_on", sa.Date(), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_source_files_sha256_hex")),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instruments.id"],
            name=op.f("fk_source_files_instrument_id_instruments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_files")),
        sa.UniqueConstraint("doc_key", name=op.f("uq_source_files_doc_key")),
        sa.UniqueConstraint("sha256", name=op.f("uq_source_files_sha256")),
    )
    op.create_index(
        op.f("ix_source_files_instrument_id"), "source_files", ["instrument_id"], unique=False
    )
    op.create_table(
        "provision_versions",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("provision_id", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("valid_period", postgresql.DATERANGE(), nullable=False),
        sa.Column("valid_from_basis", sa.String(length=16), nullable=False),
        sa.Column("source_file_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        postgresql.ExcludeConstraint(
            (sa.column("provision_id"), "="),
            (sa.column("valid_period"), "&&"),
            using="gist",
            name="ex_provision_versions_no_overlap",
        ),
        sa.CheckConstraint(
            "text_sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_provision_versions_text_sha256_hex")
        ),
        sa.CheckConstraint(
            "valid_from_basis IN ('explicit', 'inferred', 'uncertain')",
            name=op.f("ck_provision_versions_valid_from_basis"),
        ),
        sa.CheckConstraint(
            "NOT isempty(valid_period) AND NOT lower_inf(valid_period)",
            name=op.f("ck_provision_versions_valid_period_start"),
        ),
        sa.ForeignKeyConstraint(
            ["provision_id"],
            ["provisions.id"],
            name=op.f("fk_provision_versions_provision_id_provisions"),
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"],
            ["source_files.id"],
            name=op.f("fk_provision_versions_source_file_id_source_files"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provision_versions")),
    )
    op.create_index(
        "ix_provision_versions_valid_period",
        "provision_versions",
        ["valid_period"],
        unique=False,
        postgresql_using="gist",
    )
    op.create_table(
        "relations",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("relation_type", sa.String(length=16), nullable=False),
        sa.Column("source_instrument_id", sa.BigInteger(), nullable=False),
        sa.Column("source_provision_id", sa.BigInteger(), nullable=True),
        sa.Column("target_instrument_id", sa.BigInteger(), nullable=False),
        sa.Column("target_provision_id", sa.BigInteger(), nullable=True),
        sa.Column("effective_on", sa.Date(), nullable=True),
        sa.Column("effective_basis", sa.String(length=16), nullable=True),
        sa.Column("evidence_text", sa.Text(), nullable=False),
        sa.Column("evidence_source_file_id", sa.BigInteger(), nullable=True),
        sa.Column("extraction_method", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "effective_basis IS NULL OR effective_basis IN ('explicit', 'inferred', 'uncertain')",
            name=op.f("ck_relations_effective_basis"),
        ),
        sa.CheckConstraint(
            "extraction_method IN ('footnote_regex', 'text_regex', 'llm', 'manual')",
            name=op.f("ck_relations_extraction_method"),
        ),
        sa.CheckConstraint(
            "relation_type IN ('AMENDS', 'SUPERSEDES', 'WITHDRAWS', 'REFERS_TO', 'EQUIVALENT_TO')",
            name=op.f("ck_relations_relation_type"),
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1", name=op.f("ck_relations_confidence")
        ),
        sa.CheckConstraint(
            "source_instrument_id <> target_instrument_id", name=op.f("ck_relations_no_self_link")
        ),
        sa.ForeignKeyConstraint(
            ["evidence_source_file_id"],
            ["source_files.id"],
            name=op.f("fk_relations_evidence_source_file_id_source_files"),
        ),
        sa.ForeignKeyConstraint(
            ["source_instrument_id"],
            ["instruments.id"],
            name=op.f("fk_relations_source_instrument_id_instruments"),
        ),
        sa.ForeignKeyConstraint(
            ["source_provision_id"],
            ["provisions.id"],
            name=op.f("fk_relations_source_provision_id_provisions"),
        ),
        sa.ForeignKeyConstraint(
            ["target_instrument_id"],
            ["instruments.id"],
            name=op.f("fk_relations_target_instrument_id_instruments"),
        ),
        sa.ForeignKeyConstraint(
            ["target_provision_id"],
            ["provisions.id"],
            name=op.f("fk_relations_target_provision_id_provisions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_relations")),
        sa.UniqueConstraint(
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
    op.create_index(
        op.f("ix_relations_source_instrument_id"),
        "relations",
        ["source_instrument_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_relations_target_instrument_id"),
        "relations",
        ["target_instrument_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_relations_target_instrument_id"), table_name="relations")
    op.drop_index(op.f("ix_relations_source_instrument_id"), table_name="relations")
    op.drop_table("relations")
    op.drop_index(
        "ix_provision_versions_valid_period",
        table_name="provision_versions",
        postgresql_using="gist",
    )
    op.drop_table("provision_versions")
    op.drop_index(op.f("ix_source_files_instrument_id"), table_name="source_files")
    op.drop_table("source_files")
    op.drop_table("provisions")
    op.drop_table("instruments")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
