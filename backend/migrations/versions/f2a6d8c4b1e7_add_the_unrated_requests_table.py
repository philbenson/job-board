"""add the unrated requests table

Each request for a rating that brought none, kept for a day: it counts toward the
person's daily limit, and a posting whose own fault it may be waits that day.

Revision ID: f2a6d8c4b1e7
Revises: e17a94c3d5b2
Create Date: 2026-12-25 19:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2a6d8c4b1e7"
down_revision: str | Sequence[str] | None = "e17a94c3d5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "unrated_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("posting_waits", sa.Boolean(), nullable=False),
        sa.Column(
            "asked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_unrated_requests_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["postings.id"],
            name=op.f("fk_unrated_requests_posting_id_postings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unrated_requests")),
    )
    op.create_index(
        "ix_unrated_requests_person_id_asked_at", "unrated_requests", ["person_id", "asked_at"]
    )


def downgrade() -> None:
    op.drop_table("unrated_requests")
