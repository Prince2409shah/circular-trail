"""Phase 1.4: allow extraction_method 'text_similarity' for clause-to-clause EQUIVALENT_TO links.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 00:30:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = "('footnote_regex', 'text_regex', 'llm', 'manual')"
_NEW = "('footnote_regex', 'text_regex', 'text_similarity', 'llm', 'manual')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_relations_extraction_method"), "relations", type_="check")
    op.create_check_constraint(
        op.f("ck_relations_extraction_method"), "relations", f"extraction_method IN {_NEW}"
    )


def downgrade() -> None:
    # Fails if text_similarity rows exist: delete those relations first.
    op.drop_constraint(op.f("ck_relations_extraction_method"), "relations", type_="check")
    op.create_check_constraint(
        op.f("ck_relations_extraction_method"), "relations", f"extraction_method IN {_OLD}"
    )
