"""add the pasted links table

The jobs each person added by pasting their addresses, at most one live row per
person and posting, and an index that finds the attempts at one board since a
moment, which each link's state asks for.

Revision ID: 8db59b0c9a4c
Revises: 48bc4265d5af
Create Date: 2026-12-18 16:21:22.718431
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8db59b0c9a4c"
down_revision: str | Sequence[str] | None = "48bc4265d5af"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pasted_links",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("board", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column(
            "pasted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "source IN ('greenhouse', 'lever', 'ashby')",
            name=op.f("ck_pasted_links_source_is_known"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["people.id"],
            name=op.f("fk_pasted_links_person_id_people"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pasted_links")),
    )
    op.create_index(
        op.f("uq_pasted_links_live"),
        "pasted_links",
        ["person_id", "source", "board", "external_id"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    op.create_index(
        op.f("ix_fetch_runs_source_board_started_at"),
        "fetch_runs",
        ["source", "board", "started_at"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_fetch_runs_source_board_started_at"), table_name="fetch_runs")
    op.drop_index(op.f("uq_pasted_links_live"), table_name="pasted_links")
    op.drop_table("pasted_links")
