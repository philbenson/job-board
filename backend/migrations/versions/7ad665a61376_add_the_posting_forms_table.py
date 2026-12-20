"""add the posting forms table

How much writing each posting's application form asks for. A form goes with its
posting.

Revision ID: 7ad665a61376
Revises: 8d4c5b7e1f29
Create Date: 2026-12-20 13:19:05.977858
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7ad665a61376"
down_revision: str | Sequence[str] | None = "8d4c5b7e1f29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "posting_forms",
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("written_answers", sa.SmallInteger(), nullable=True),
        sa.Column("long_answers", sa.SmallInteger(), nullable=True),
        sa.CheckConstraint(
            "0 <= long_answers AND long_answers <= written_answers",
            name=op.f("ck_posting_forms_long_among_written"),
        ),
        sa.CheckConstraint(
            "(written_answers IS NULL) = (long_answers IS NULL)",
            name=op.f("ck_posting_forms_counted_together"),
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["postings.id"],
            name=op.f("fk_posting_forms_posting_id_postings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("posting_id", name=op.f("pk_posting_forms")),
    )


def downgrade() -> None:
    op.drop_table("posting_forms")
