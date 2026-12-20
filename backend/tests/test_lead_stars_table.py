"""The table of the leads people starred: one row for a person and posting."""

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


def star(connection: Connection, person: int, posting: int) -> None:
    connection.execute(
        text("INSERT INTO lead_stars (person_id, posting_id) VALUES (:person, :posting)"),
        {"person": person, "posting": posting},
    )


def test_a_person_stars_a_posting_once(connection: Connection) -> None:
    person, posting = add(connection)
    star(connection, person, posting)

    with pytest.raises(IntegrityError, match="pk_lead_stars"):
        star(connection, person, posting)


def test_a_star_says_when_it_was_given(connection: Connection) -> None:
    person, posting = add(connection)
    star(connection, person, posting)

    given_now = connection.execute(
        text("SELECT starred_at = now() FROM lead_stars WHERE person_id = :id"), {"id": person}
    ).scalar_one()
    assert given_now


def test_stars_go_with_their_person_but_hold_their_posting(connection: Connection) -> None:
    person, posting = add(connection)
    star(connection, person, posting)

    with pytest.raises(IntegrityError, match="fk_lead_stars_posting_id"), connection.begin_nested():
        connection.execute(text("DELETE FROM postings WHERE id = :id"), {"id": posting})

    connection.execute(text("DELETE FROM people WHERE id = :id"), {"id": person})
    left = connection.execute(
        text("SELECT count(*) FROM lead_stars WHERE posting_id = :id"), {"id": posting}
    ).scalar_one()
    assert left == 0
