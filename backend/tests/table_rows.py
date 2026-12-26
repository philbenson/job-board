"""A person or a posting with nothing in it to notice, for a test of another
table, and a way to run one statement on the database.
"""

import secrets
from typing import Any

from sqlalchemy import Connection, create_engine, text

_NEW_PERSON = "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"


def run(database_url: str, sql: str, **values: Any) -> list[Any]:
    """The rows one statement returns, in a transaction and on a connection of its own."""
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            result = connection.execute(text(sql), values)
            return list(result) if result.returns_rows else []
    finally:
        engine.dispose()


def _new_user() -> str:
    return f"user_{secrets.token_hex(12)}"


def new_person(connection: Connection) -> int:
    """A person in the test's transaction, gone when it is rolled back."""
    person: int = connection.execute(text(_NEW_PERSON), {"user": _new_user()}).scalar_one()
    return person


def new_saved_person(database_url: str) -> int:
    """A person any connection finds, whom the test removes after."""
    (row,) = run(database_url, _NEW_PERSON, user=_new_user())
    person: int = row.id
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
