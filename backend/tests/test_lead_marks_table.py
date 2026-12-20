"""The table of what people did about their leads: one mark for a person and posting."""

import secrets
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError


@pytest.fixture
def connection(migrated_database_url: str) -> Iterator[Connection]:
    """A connection whose writes are rolled back when the test ends."""
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        yield connection
        connection.rollback()
    engine.dispose()


def add(connection: Connection) -> tuple[int, int]:
    """A person and a posting."""
    person: int = connection.execute(
        text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
        {"user": f"user_{secrets.token_hex(12)}"},
    ).scalar_one()
    posting: int = connection.execute(
        text(
            "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
            "first_seen_at, last_seen_at) VALUES ('greenhouse', 'example', :external, "
            "'Harbour Engineer', 'https://boards.example.com/1', now(), now(), now()) "
            "RETURNING id"
        ),
        {"external": str(secrets.randbelow(10**12))},
    ).scalar_one()
    return person, posting


def mark(
    connection: Connection, person: int, posting: int, kind: str, reason: str | None = None
) -> None:
    connection.execute(
        text(
            "INSERT INTO lead_marks (person_id, posting_id, kind, reason, lead) "
            "VALUES (:person, :posting, :kind, :reason, '{}')"
        ),
        {"person": person, "posting": posting, "kind": kind, "reason": reason},
    )


def test_a_person_marks_a_posting_once_whatever_the_kind(connection: Connection) -> None:
    person, posting = add(connection)
    mark(connection, person, posting, "applied")

    with pytest.raises(IntegrityError, match="uq_lead_marks_person_id_posting_id"):
        mark(connection, person, posting, "passed")


def test_a_mark_of_an_unknown_kind_is_refused(connection: Connection) -> None:
    person, posting = add(connection)

    with pytest.raises(IntegrityError, match="ck_lead_marks_kind"):
        mark(connection, person, posting, "starred")


def test_only_a_pass_carries_a_reason(connection: Connection) -> None:
    person, posting = add(connection)
    mark(connection, person, posting, "passed", "Too far.")
    other_person, other_posting = add(connection)

    with pytest.raises(IntegrityError, match="ck_lead_marks_reason_only_when_passed"):
        mark(connection, other_person, other_posting, "applied", "Too far.")


def test_marks_go_with_their_person_but_hold_their_posting(connection: Connection) -> None:
    person, posting = add(connection)
    mark(connection, person, posting, "applied")

    with pytest.raises(IntegrityError, match="fk_lead_marks_posting_id"), connection.begin_nested():
        connection.execute(text("DELETE FROM postings WHERE id = :id"), {"id": posting})

    connection.execute(text("DELETE FROM people WHERE id = :id"), {"id": person})
    left = connection.execute(
        text("SELECT count(*) FROM lead_marks WHERE posting_id = :id"), {"id": posting}
    ).scalar_one()
    assert left == 0
