"""count what questions about leads ask for

What each day's requests came to is counted by what they were made for, and a
question about the person's leads is a third purpose. Going back deletes those
counts, since the version before has no name for them.

Revision ID: e40dcd8bcb97
Revises: 40d0384a9d82
Create Date: 2026-12-24 08:35:33.900321
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e40dcd8bcb97"
down_revision: str | Sequence[str] | None = "40d0384a9d82"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PURPOSE_IS_KNOWN = "ck_model_usage_purpose_is_known"


def upgrade() -> None:
    op.drop_constraint(op.f(PURPOSE_IS_KNOWN), "model_usage")
    op.create_check_constraint(
        op.f(PURPOSE_IS_KNOWN), "model_usage", "purpose IN ('scoring', 'interview', 'questions')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM model_usage WHERE purpose = 'questions'")
    op.drop_constraint(op.f(PURPOSE_IS_KNOWN), "model_usage")
    op.create_check_constraint(
        op.f(PURPOSE_IS_KNOWN), "model_usage", "purpose IN ('scoring', 'interview')"
    )
