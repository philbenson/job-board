"""add the job notes table

What each person keeps beside a job for themselves: a note, and the details that
they looked up. A row goes with its person and with its posting.

Revision ID: a1f49c6e83d2
Revises: e83d5a16c7b4
Create Date: 2026-12-30 23:47:14.980343
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a1f49c6e83d2"
down_revision: str | Sequence[str] | None = "e83d5a16c7b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_notes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("own_fit", sa.SmallInteger(), nullable=True),
        sa.Column("still_weighing", sa.Text(), nullable=True),
        sa.Column("pay_to_ask", sa.Integer(), nullable=True),
        sa.Column("pay_asked", sa.Integer(), nullable=True),
        sa.Column("posted_pay_low", sa.Integer(), nullable=True),
        sa.Column("posted_pay_high", sa.Integer(), nullable=True),
        sa.Column("office_days", sa.SmallInteger(), nullable=True),
        sa.Column("must_move", sa.Boolean(), nullable=True),
        sa.Column("agency", sa.Text(), nullable=True),
        sa.Column("technologies", sa.Text(), nullable=True),
        sa.Column("workplace_rating", JSONB(none_as_null=True), nullable=True),
        sa.Column("application_form", JSONB(none_as_null=True), nullable=True),
        sa.Column("further_links", JSONB(none_as_null=True), nullable=True),
        sa.CheckConstraint(
            "own_fit BETWEEN 1 AND 5", name=op.f("ck_job_notes_own_fit_on_the_scale")
        ),
        sa.CheckConstraint(
            "pay_to_ask BETWEEN 1 AND 10000000 AND pay_asked BETWEEN 1 AND 10000000 "
            "AND posted_pay_low BETWEEN 1 AND 10000000 "
            "AND posted_pay_high BETWEEN 1 AND 10000000",
            name=op.f("ck_job_notes_pay_within_the_limit"),
        ),
        sa.CheckConstraint(
            "posted_pay_low <= posted_pay_high", name=op.f("ck_job_notes_posted_pay_in_order")
        ),
        sa.CheckConstraint(
            "office_days BETWEEN 1 AND 5", name=op.f("ck_job_notes_office_days_in_a_week")
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_job_notes_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["postings.id"],
            name=op.f("fk_job_notes_posting_id_postings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_notes")),
        sa.UniqueConstraint(
            "person_id", "posting_id", name=op.f("uq_job_notes_person_id_posting_id")
        ),
    )


def downgrade() -> None:
    op.drop_table("job_notes")
