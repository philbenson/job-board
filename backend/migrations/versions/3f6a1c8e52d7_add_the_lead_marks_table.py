"""add the lead marks table

What each person did about a lead, applied for the job or passed on it, with
the lead as it stood then. A posting someone marked cannot be deleted.

Revision ID: 3f6a1c8e52d7
Revises: cd2e14b3f8d6
Create Date: 2026-12-19 20:05:11.402716
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3f6a1c8e52d7"
down_revision: str | Sequence[str] | None = "cd2e14b3f8d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lead_marks",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("lead", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "marked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('applied', 'passed')", name=op.f("ck_lead_marks_kind")),
        sa.CheckConstraint(
            "kind = 'passed' OR reason IS NULL",
            name=op.f("ck_lead_marks_reason_only_when_passed"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_lead_marks_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["postings.id"],
            name=op.f("fk_lead_marks_posting_id_postings"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lead_marks")),
        sa.UniqueConstraint(
            "person_id", "posting_id", name=op.f("uq_lead_marks_person_id_posting_id")
        ),
    )


def downgrade() -> None:
    op.drop_table("lead_marks")
