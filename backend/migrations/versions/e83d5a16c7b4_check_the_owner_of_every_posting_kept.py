"""check the owner of every posting kept

The revision before added a key and a check to the postings without reading the rows.
This one reads them, and makes the index that finds a person's own.

It commits what came before it, and then runs outside of any transaction. Each statement
takes a lock that lets everybody else read and write the postings while it reads them all.
One that gives up leaves the others done, and this can be run again.

Revision ID: e83d5a16c7b4
Revises: c4b71e0d92f6
Create Date: 2026-12-30 19:21:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e83d5a16c7b4"
down_revision: str | Sequence[str] | None = "c4b71e0d92f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEY = "fk_postings_person_id_people"
CHECK = "ck_postings_owned_when_own"
INDEX = "ix_postings_person_id"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for constraint in (KEY, CHECK):
            op.execute(f"ALTER TABLE postings VALIDATE CONSTRAINT {constraint}")
        # A build that gave up leaves an index that no query uses.
        op.drop_index(op.f(INDEX), "postings", if_exists=True, postgresql_concurrently=True)
        op.create_index(
            op.f(INDEX),
            "postings",
            ["person_id"],
            postgresql_where=sa.text("person_id IS NOT NULL"),
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    op.drop_index(op.f(INDEX), "postings")
    # As the revision before left them. Nothing takes back that the rows were read.
    op.drop_constraint(op.f(KEY), "postings")
    op.drop_constraint(op.f(CHECK), "postings")
    op.create_foreign_key(
        op.f(KEY),
        "postings",
        "people",
        ["person_id"],
        ["id"],
        ondelete="CASCADE",
        postgresql_not_valid=True,
    )
    op.create_check_constraint(
        op.f(CHECK),
        "postings",
        "(source = 'own') = (person_id IS NOT NULL)",
        postgresql_not_valid=True,
    )
