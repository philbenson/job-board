"""add the lead questions table

What a person asked about their own leads, one row for each question. The words
of the question and of its answer stay only while it is the last one asked.

Revision ID: 8ebf3873784b
Revises: e40dcd8bcb97
Create Date: 2026-12-24 08:35:34.152914
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8ebf3873784b"
down_revision: str | Sequence[str] | None = "e40dcd8bcb97"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


FAILURE_IS_KNOWN = (
    "failure IN ('timed-out', 'connection-error', 'rejected', 'not-permitted', "
    "'model-not-found', 'no-credit', 'rate-limited', 'server-error', 'refused', "
    "'cut-off', 'declined', 'empty-reply', 'not-sealed-here', 'unopenable', "
    "'key-gone', 'interrupted', 'unexpected')"
)


def upgrade() -> None:
    op.create_table(
        "lead_questions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "asked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("question", sa.Text(), nullable=True),
        sa.Column("answer", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("about_posting_id", sa.BigInteger(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.CheckConstraint(FAILURE_IS_KNOWN, name=op.f("ck_lead_questions_failure_is_known")),
        sa.CheckConstraint(
            "num_nonnulls(answer, failure) = 0 "
            "OR (finished_at IS NOT NULL AND num_nonnulls(answer, failure) = 1)",
            name=op.f("ck_lead_questions_ends_once"),
        ),
        sa.ForeignKeyConstraint(
            ["about_posting_id"],
            ["postings.id"],
            name=op.f("fk_lead_questions_about_posting_id_postings"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_lead_questions_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lead_questions")),
    )
    op.create_index(
        "ix_lead_questions_person_id_asked_at", "lead_questions", ["person_id", "asked_at"]
    )


def downgrade() -> None:
    op.drop_table("lead_questions")
