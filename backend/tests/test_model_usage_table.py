"""The table of what each day's requests on a person's key came to."""

import secrets
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

from job_board.usage.purposes import PURPOSES

COUNTS = ("calls", "input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")
PAST_AN_INTEGER = 2**31  # a year of long prompts can pass what a 32-bit column holds


@pytest.fixture
def connection(migrated_database_url: str) -> Iterator[Connection]:
    """A connection whose writes are rolled back when the test ends."""
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        yield connection
        connection.rollback()
    engine.dispose()


@pytest.fixture
def person(connection: Connection) -> int:
    made: int = connection.execute(
        text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
        {"user": f"user_{secrets.token_hex(12)}"},
    ).scalar_one()
    return made


def count(connection: Connection, person: int, purpose: str, **counts: int) -> None:
    connection.execute(
        text(
            "INSERT INTO model_usage (person_id, day, purpose, model, calls, input_tokens, "
            "cache_read_tokens, cache_write_tokens, output_tokens) VALUES (:person, '2026-12-01', "
            ":purpose, 'a-model', :calls, :input_tokens, :cache_read_tokens, :cache_write_tokens, "
            ":output_tokens)"
        ),
        {"person": person, "purpose": purpose, **dict.fromkeys(COUNTS, 0), **counts},
    )


def test_a_day_has_one_row_for_each_purpose_the_code_names(
    connection: Connection, person: int
) -> None:
    for purpose in PURPOSES:
        count(connection, person, purpose)

    with pytest.raises(IntegrityError, match="pk_model_usage"):
        count(connection, person, PURPOSES[0])


def test_a_purpose_the_code_does_not_name_is_refused(connection: Connection, person: int) -> None:
    with pytest.raises(IntegrityError, match="ck_model_usage_purpose_is_known"):
        count(connection, person, "something-else")


@pytest.mark.parametrize("column", COUNTS)
def test_a_count_can_be_large_and_never_negative(
    connection: Connection, person: int, column: str
) -> None:
    count(connection, person, "scoring", **{column: PAST_AN_INTEGER})

    with pytest.raises(IntegrityError, match="ck_model_usage_none_negative"):
        count(connection, person, "interview", **{column: -1})
