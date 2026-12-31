"""add the job documents table

The texts that each person keeps beside a job: a resume, a letter, a guide, notes or a
briefing. A row goes with its person and with its posting.

Revision ID: b7c3e19d5a42
Revises: a4d92c7e5b18
Create Date: 2026-12-31 01:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7c3e19d5a42"
down_revision: str | Sequence[str] | None = "a4d92c7e5b18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_documents",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("about", sa.Text(), nullable=True),
        sa.Column("written_on", sa.Date(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('resume', 'cover-letter', 'interview-guide', 'notes', 'briefing')",
            name=op.f("ck_job_documents_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_job_documents_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["postings.id"],
            name=op.f("fk_job_documents_posting_id_postings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_documents")),
    )
    op.create_index(
        op.f("ix_job_documents_person_id_job_documents_posting_id"),
        "job_documents",
        ["person_id", "posting_id"],
    )


def downgrade() -> None:
    op.drop_table("job_documents")
