"""drop the constraint on a person and a provider

A person has one key, whichever provider it is of, so the constraint on the person
says all that this one did. A save answers for that one alone: of two first saves
that wrote at once, one could meet this one instead, and failed.

A version that saves a key by this constraint cannot save one once it is gone, so
none may still be serving.

Revision ID: 8c3e5a90f2b7
Revises: d2f6b8c41a97
Create Date: 2026-12-25 06:41:46.830802
"""

from collections.abc import Sequence

from alembic import op

revision: str = "8c3e5a90f2b7"
down_revision: str | Sequence[str] | None = "d2f6b8c41a97"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


CONSTRAINT = "uq_model_keys_person_id_provider"


def upgrade() -> None:
    op.drop_constraint(op.f(CONSTRAINT), "model_keys")


def downgrade() -> None:
    op.create_unique_constraint(op.f(CONSTRAINT), "model_keys", ["person_id", "provider"])
