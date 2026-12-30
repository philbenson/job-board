"""let a posting belong to one person

A posting of the source "own" is one that a person added, and it goes with them. Every
other is shared, and has no owner.

Adding the key and the check locks the table against everybody, and reading each row
then would keep the fetcher and the older version waiting. So neither reads the rows
kept here: the next revision does, once this one is committed.

Going back deletes the postings that have an owner, and what their person has on them.
The version before could answer anybody about one of them by its number, and deleting a
person would leave them.

Revision ID: c4b71e0d92f6
Revises: a4e7c20b95d3
Create Date: 2026-12-30 19:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4b71e0d92f6"
down_revision: str | Sequence[str] | None = "a4e7c20b95d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("postings", sa.Column("person_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_postings_person_id_people"),
        "postings",
        "people",
        ["person_id"],
        ["id"],
        ondelete="CASCADE",
        postgresql_not_valid=True,
    )
    op.create_check_constraint(
        op.f("ck_postings_owned_when_own"),
        "postings",
        "(source = 'own') = (person_id IS NOT NULL)",
        postgresql_not_valid=True,
    )


def downgrade() -> None:
    # Each of these would refuse the deletion of its posting. The other tables let it go.
    for table in ("lead_stars", "lead_marks", "lead_writings"):
        op.execute(
            f"DELETE FROM {table} WHERE posting_id IN "
            "(SELECT id FROM postings WHERE person_id IS NOT NULL)"
        )
    op.execute("DELETE FROM postings WHERE person_id IS NOT NULL")
    op.drop_column("postings", "person_id")
