"""Add provisions.ordinal: document order, so as-of queries return 2 before 10.

Existing rows (if any) are backfilled in id order per instrument, which is insertion order;
the 1.2 loader then overwrites them with the true position from the parsed page.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20 12:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Three steps because a NOT NULL column cannot be added to a table that already has rows
    # without a value: add nullable, backfill, then tighten.
    op.add_column("provisions", sa.Column("ordinal", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE provisions AS p
        SET ordinal = o.rn
        FROM (
            SELECT id, row_number() OVER (PARTITION BY instrument_id ORDER BY id) AS rn
            FROM provisions
        ) AS o
        WHERE o.id = p.id
        """
    )
    op.alter_column("provisions", "ordinal", nullable=False)
    op.create_index(
        "ix_provisions_instrument_id_ordinal", "provisions", ["instrument_id", "ordinal"]
    )


def downgrade() -> None:
    op.drop_index("ix_provisions_instrument_id_ordinal", table_name="provisions")
    op.drop_column("provisions", "ordinal")
