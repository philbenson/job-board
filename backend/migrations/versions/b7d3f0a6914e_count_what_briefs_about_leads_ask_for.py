"""count what briefs about leads ask for

What each day's requests came to is counted by what they were made for, and a
brief about one lead is a fourth purpose. Going back deletes those counts, since
the version before has no name for them.

Revision ID: b7d3f0a6914e
Revises: c1d8a57e02b4
Create Date: 2026-12-24 12:16:28.830070
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b7d3f0a6914e"
down_revision: str | Sequence[str] | None = "c1d8a57e02b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PURPOSE_IS_KNOWN = "ck_model_usage_purpose_is_known"


def upgrade() -> None:
    op.drop_constraint(op.f(PURPOSE_IS_KNOWN), "model_usage")
    op.create_check_constraint(
        op.f(PURPOSE_IS_KNOWN),
        "model_usage",
        "purpose IN ('scoring', 'interview', 'questions', 'briefs')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM model_usage WHERE purpose = 'briefs'")
    op.drop_constraint(op.f(PURPOSE_IS_KNOWN), "model_usage")
    op.create_check_constraint(
        op.f(PURPOSE_IS_KNOWN), "model_usage", "purpose IN ('scoring', 'interview', 'questions')"
    )
