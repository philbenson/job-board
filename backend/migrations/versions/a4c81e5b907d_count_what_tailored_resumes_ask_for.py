"""count what resumes cut for a job ask for

What each day's requests came to is counted by what they were made for, and a
resume cut for one lead is a fifth purpose. Going back deletes those counts, since
the version before has no name for them.

Revision ID: a4c81e5b907d
Revises: 3f7a92c0d6e8
Create Date: 2026-12-24 17:49:33.905127
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a4c81e5b907d"
down_revision: str | Sequence[str] | None = "3f7a92c0d6e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PURPOSE_IS_KNOWN = "ck_model_usage_purpose_is_known"


def upgrade() -> None:
    op.drop_constraint(op.f(PURPOSE_IS_KNOWN), "model_usage")
    op.create_check_constraint(
        op.f(PURPOSE_IS_KNOWN),
        "model_usage",
        "purpose IN ('scoring', 'interview', 'questions', 'briefs', 'resumes')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM model_usage WHERE purpose = 'resumes'")
    op.drop_constraint(op.f(PURPOSE_IS_KNOWN), "model_usage")
    op.create_check_constraint(
        op.f(PURPOSE_IS_KNOWN),
        "model_usage",
        "purpose IN ('scoring', 'interview', 'questions', 'briefs')",
    )
