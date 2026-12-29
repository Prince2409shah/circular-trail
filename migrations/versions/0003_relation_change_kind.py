"""Phase 1.3: room for amendments extracted from footnotes.

- relations.change_kind: amended / inserted / deleted, what the footnote says was done to
  the target clause. Phase 1.4 needs it: an inserted clause has no earlier wording.
- instruments.rbi_id: the Id in NotificationUser.aspx?Id=..., so a circular reached through
  a footnote link and the same circular saved later as a page resolve to one row.
- regulator 'GOI' and instrument_type 'gazette_notification': some KYC footnotes cite
  Government of India Gazette notifications (G.S.R. ...(E)) that amended the PML Rules.

All three changes only widen what is allowed, so existing rows stay valid.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20 20:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_TYPES = "('master_direction', 'direction', 'circular', 'amendment')"
_NEW_TYPES = "('master_direction', 'direction', 'circular', 'amendment', 'gazette_notification')"


def upgrade() -> None:
    op.add_column("relations", sa.Column("change_kind", sa.String(length=16), nullable=True))
    op.create_check_constraint(
        op.f("ck_relations_change_kind"),
        "relations",
        "change_kind IS NULL OR change_kind IN ('amended', 'inserted', 'deleted')",
    )

    op.add_column("instruments", sa.Column("rbi_id", sa.Integer(), nullable=True))
    op.create_unique_constraint(op.f("uq_instruments_rbi_id"), "instruments", ["rbi_id"])

    # A CHECK cannot be altered in place: drop and recreate with the wider list.
    op.drop_constraint(op.f("ck_instruments_regulator"), "instruments", type_="check")
    op.create_check_constraint(
        op.f("ck_instruments_regulator"), "instruments", "regulator IN ('RBI', 'SEBI', 'GOI')"
    )
    op.drop_constraint(op.f("ck_instruments_instrument_type"), "instruments", type_="check")
    op.create_check_constraint(
        op.f("ck_instruments_instrument_type"), "instruments", f"instrument_type IN {_NEW_TYPES}"
    )


def downgrade() -> None:
    # Fails loudly if GOI or gazette rows exist: delete those relations first. Silently
    # deleting legal evidence in a downgrade would be worse than refusing.
    op.drop_constraint(op.f("ck_instruments_instrument_type"), "instruments", type_="check")
    op.create_check_constraint(
        op.f("ck_instruments_instrument_type"), "instruments", f"instrument_type IN {_OLD_TYPES}"
    )
    op.drop_constraint(op.f("ck_instruments_regulator"), "instruments", type_="check")
    op.create_check_constraint(
        op.f("ck_instruments_regulator"), "instruments", "regulator IN ('RBI', 'SEBI')"
    )
    op.drop_constraint(op.f("uq_instruments_rbi_id"), "instruments", type_="unique")
    op.drop_column("instruments", "rbi_id")
    op.drop_constraint(op.f("ck_relations_change_kind"), "relations", type_="check")
    op.drop_column("relations", "change_kind")
