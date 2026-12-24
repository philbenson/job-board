"""let an interview end because its key is gone

A turn stops once the key it asks on is removed, replaced or refused, and says
so by a failure of its own. Going back reads such a turn as interrupted, since
the version before has no name for it, and a retry goes on from either.

Revision ID: c1d8a57e02b4
Revises: 8ebf3873784b
Create Date: 2026-12-24 10:33:07.214903
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c1d8a57e02b4"
down_revision: str | Sequence[str] | None = "8ebf3873784b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


FAILURE_IS_KNOWN = "ck_interviews_failure_is_known"
# In the order the models name them, on either side of the new one.
BEFORE_IT = (
    "'timed-out', 'connection-error', 'rejected', 'not-permitted', "
    "'model-not-found', 'no-credit', 'rate-limited', 'server-error', 'refused', "
    "'cut-off', 'declined', 'empty-reply', 'not-sealed-here', 'unopenable'"
)
AFTER_IT = "'interrupted', 'unexpected'"


def upgrade() -> None:
    op.drop_constraint(op.f(FAILURE_IS_KNOWN), "interviews")
    op.create_check_constraint(
        op.f(FAILURE_IS_KNOWN),
        "interviews",
        f"failure IN ({BEFORE_IT}, 'key-gone', {AFTER_IT})",
    )


def downgrade() -> None:
    op.execute("UPDATE interviews SET failure = 'interrupted' WHERE failure = 'key-gone'")
    op.drop_constraint(op.f(FAILURE_IS_KNOWN), "interviews")
    op.create_check_constraint(
        op.f(FAILURE_IS_KNOWN), "interviews", f"failure IN ({BEFORE_IT}, {AFTER_IT})"
    )
