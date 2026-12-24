"""let the lead writings hold a resume cut for a job

A second kind of thing is written about a lead: the person's own resume, cut and
ordered for the job. Going back deletes them, their person's changes to them too,
since the version before has no name for them.

Revision ID: 3f7a92c0d6e8
Revises: 4b7f0c92d6e1
Create Date: 2026-12-24 17:42:10.318264
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3f7a92c0d6e8"
down_revision: str | Sequence[str] | None = "4b7f0c92d6e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


KIND_IS_KNOWN = "ck_lead_writings_kind_is_known"


def upgrade() -> None:
    op.drop_constraint(op.f(KIND_IS_KNOWN), "lead_writings")
    op.create_check_constraint(op.f(KIND_IS_KNOWN), "lead_writings", "kind IN ('brief', 'resume')")


def downgrade() -> None:
    op.execute("DELETE FROM lead_writings WHERE kind = 'resume'")
    op.drop_constraint(op.f(KIND_IS_KNOWN), "lead_writings")
    op.create_check_constraint(op.f(KIND_IS_KNOWN), "lead_writings", "kind IN ('brief')")
