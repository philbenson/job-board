"""A person or a posting with nothing in it to notice, for a test of another table."""

import secrets

from sqlalchemy import Connection, text


def new_person(connection: Connection) -> int:
    """A person in the test's transaction, gone when it is rolled back."""
    person: int = connection.execute(
        text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
        {"user": f"user_{secrets.token_hex(12)}"},
    ).scalar_one()
    return person


def new_posting(connection: Connection) -> int:
    """A posting in the test's transaction, gone when it is rolled back."""
    posting: int = connection.execute(
        text(
            "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
            "first_seen_at, last_seen_at) VALUES ('greenhouse', 'example', :external, "
            "'Harbour Engineer', 'https://boards.example.com/1', now(), now(), now()) "
            "RETURNING id"
        ),
        {"external": secrets.token_hex(12)},
    ).scalar_one()
    return posting
