"""add the lead stars table

The leads each person starred, which stand above their others. A posting
someone starred cannot be deleted.

Revision ID: 8d4c5b7e1f29
Revises: 3f6a1c8e52d7
Create Date: 2026-12-20 16:10:42.518307
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8d4c5b7e1f29"
down_revision: str | Sequence[str] | None = "3f6a1c8e52d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "lead_stars",
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "starred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_lead_stars_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["postings.id"],
            name=op.f("fk_lead_stars_posting_id_postings"),
        ),
        sa.PrimaryKeyConstraint("person_id", "posting_id", name=op.f("pk_lead_stars")),
    )


def downgrade() -> None:
    op.drop_table("lead_stars")
