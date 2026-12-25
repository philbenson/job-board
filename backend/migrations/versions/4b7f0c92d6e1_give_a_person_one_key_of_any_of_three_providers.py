"""give a person one key, of any of three providers

A key of OpenAI's or Google's can be saved, and a person has one key whichever
provider it is of. No row is lost on the way: until now the check let in one
provider's keys, and a person had one of them.

The constraint on a person and a provider stays, though the new one says more:
the version still serving while this runs saves a key by it. It can go once no
version that saves by it still serves.

Going back deletes the keys of the two new providers, which the version before
could neither open nor show, and their owners enter one again. It reads a turn, a
question or a brief that ended in one of the two new ways as refused, since the
version before has no name for either. So run it before that version is put back,
which knows a closed list of the ways a run can end and otherwise answers 500 to a
person whose last interview turn, question or brief ended in a new one.

Revision ID: 4b7f0c92d6e1
Revises: 5e92c4d81f3a
Create Date: 2026-12-24 13:12:40.518274
"""

from collections.abc import Sequence

from alembic import op

revision: str = "4b7f0c92d6e1"
down_revision: str | Sequence[str] | None = "5e92c4d81f3a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PROVIDER_IS_KNOWN = "ck_model_keys_provider_is_known"
ONE_KEY_A_PERSON = "uq_model_keys_person_id"
# The tables that keep how a run ended, each held to the same list.
FAILURE_IS_KNOWN = {
    "interviews": "ck_interviews_failure_is_known",
    "lead_questions": "ck_lead_questions_failure_is_known",
    "lead_writings": "ck_lead_writings_failure_is_known",
}
# In the order the models name them, on either side of the new ones.
BEFORE_THEM = "'timed-out', 'connection-error', 'rejected', 'not-permitted', 'model-not-found'"
NEW = "'country-refused', 'billing-or-country'"
AFTER_THEM = (
    "'no-credit', 'rate-limited', 'server-error', 'refused', 'cut-off', 'declined', "
    "'empty-reply', 'not-sealed-here', 'unopenable', 'key-gone', 'interrupted', 'unexpected'"
)


def _hold_failures_to(codes: str) -> None:
    for table, constraint in FAILURE_IS_KNOWN.items():
        op.drop_constraint(op.f(constraint), table)
        op.create_check_constraint(op.f(constraint), table, f"failure IN ({codes})")


def upgrade() -> None:
    op.drop_constraint(op.f(PROVIDER_IS_KNOWN), "model_keys")
    op.create_check_constraint(
        op.f(PROVIDER_IS_KNOWN), "model_keys", "provider IN ('anthropic', 'openai', 'google')"
    )
    op.create_unique_constraint(op.f(ONE_KEY_A_PERSON), "model_keys", ["person_id"])
    _hold_failures_to(f"{BEFORE_THEM}, {NEW}, {AFTER_THEM}")


def downgrade() -> None:
    for table in FAILURE_IS_KNOWN:
        op.execute(f"UPDATE {table} SET failure = 'refused' WHERE failure IN ({NEW})")
    _hold_failures_to(f"{BEFORE_THEM}, {AFTER_THEM}")
    op.drop_constraint(op.f(ONE_KEY_A_PERSON), "model_keys")
    op.execute("DELETE FROM model_keys WHERE provider IN ('openai', 'google')")
    op.drop_constraint(op.f(PROVIDER_IS_KNOWN), "model_keys")
    op.create_check_constraint(op.f(PROVIDER_IS_KNOWN), "model_keys", "provider = 'anthropic'")
