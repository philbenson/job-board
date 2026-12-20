"""add the application updates table

Revision ID: 967ec5aa70d2
Revises: 8d4c5b7e1f29
Create Date: 2026-12-20 12:46:29.941905
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "967ec5aa70d2"
down_revision: str | Sequence[str] | None = "8d4c5b7e1f29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "application_updates",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("mark_id", sa.BigInteger(), nullable=False),
        sa.Column("happened_on", sa.Date(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "written_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "stage IN ('heard-back', 'recruiter-screen', 'interview', 'final-round', 'offer', "
            "'rejected', 'withdrew', 'no-response')",
            name=op.f("ck_application_updates_stage"),
        ),
        sa.ForeignKeyConstraint(
            ["mark_id"],
            ["lead_marks.id"],
            name=op.f("fk_application_updates_mark_id_lead_marks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_updates")),
    )
    op.create_index(op.f("ix_application_updates_mark_id"), "application_updates", ["mark_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_application_updates_mark_id"), table_name="application_updates")
    op.drop_table("application_updates")
