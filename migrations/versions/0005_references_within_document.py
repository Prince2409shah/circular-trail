"""Phase 4.1: allow REFERS_TO links between two clauses of the same instrument.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-25 15:00:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = "source_instrument_id <> target_instrument_id"
_NEW = (
    "source_instrument_id <> target_instrument_id OR (relation_type = 'REFERS_TO' "
    "AND source_provision_id IS NOT NULL AND target_provision_id IS NOT NULL "
    "AND source_provision_id <> target_provision_id)"
)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_relations_no_self_link"), "relations", type_="check")
    op.create_check_constraint(op.f("ck_relations_no_self_link"), "relations", _NEW)


def downgrade() -> None:
    # These links can be rebuilt with `ingestion.cli ingest`, so they are removed, not kept.
    op.execute(
        "DELETE FROM relations WHERE relation_type = 'REFERS_TO' "
        "AND source_instrument_id = target_instrument_id"
    )
    op.drop_constraint(op.f("ck_relations_no_self_link"), "relations", type_="check")
    op.create_check_constraint(op.f("ck_relations_no_self_link"), "relations", _OLD)
