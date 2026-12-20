"""The table of what happened after a person applied: dated updates on one of their marks."""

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


def application(connection: Connection) -> int:
    """A mark that says a person applied for a job."""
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
    mark: int = connection.execute(
        text(
            "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
            "VALUES (:person, :posting, 'applied', '{}') RETURNING id"
        ),
        {"person": person, "posting": posting},
    ).scalar_one()
    return mark


def update(connection: Connection, mark: int, stage: str) -> None:
    connection.execute(
        text(
            "INSERT INTO application_updates (mark_id, happened_on, stage) "
            "VALUES (:mark, '2026-12-18', :stage)"
        ),
        {"mark": mark, "stage": stage},
    )


def test_updates_go_with_the_mark_they_are_on_and_no_other(connection: Connection) -> None:
    gone, left = application(connection), application(connection)
    for mark in (gone, gone, left):
        update(connection, mark, "interview")

    connection.execute(text("DELETE FROM lead_marks WHERE id = :id"), {"id": gone})

    kept = connection.execute(
        text("SELECT mark_id FROM application_updates WHERE mark_id IN (:gone, :left)"),
        {"gone": gone, "left": left},
    ).scalars()
    assert list(kept) == [left]


def test_an_update_at_an_unknown_stage_is_refused(connection: Connection) -> None:
    mark = application(connection)

    with pytest.raises(IntegrityError, match="ck_application_updates_stage"):
        update(connection, mark, "daydreaming")
