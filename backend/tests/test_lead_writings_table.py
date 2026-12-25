"""The table of what a model wrote about a person's leads."""

import secrets
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

from job_board.on_request.failures import INTERVIEW_FAILURES
from job_board.writing_kinds import WRITING_KINDS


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


@pytest.fixture
def posting(connection: Connection) -> int:
    made: int = connection.execute(
        text(
            "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
            "first_seen_at, last_seen_at) VALUES ('greenhouse', 'quillfeather', :external_id, "
            "'Harbour Engineer', 'https://boards.example.com/1', now(), now(), now()) RETURNING id"
        ),
        {"external_id": secrets.token_hex(6)},
    ).scalar_one()
    return made


def ask(connection: Connection, person: int, posting: int, **values: str) -> int:
    """One asked for; ``values`` are written as SQL, over an unfinished row's."""
    row = {"kind": "'brief'", **values}
    made: int = connection.execute(
        text(
            f"INSERT INTO lead_writings (person_id, posting_id, {', '.join(row)}) "
            f"VALUES (:person, :posting, {', '.join(row.values())}) RETURNING id"
        ),
        {"person": person, "posting": posting},
    ).scalar_one()
    return made


def test_one_starts_unfinished_and_stamped(
    connection: Connection, person: int, posting: int
) -> None:
    asked = ask(connection, person, posting)

    row = connection.execute(
        text(
            "SELECT document, finished_at, failure, asked_at IS NOT NULL "
            "FROM lead_writings WHERE id = :id"
        ),
        {"id": asked},
    ).one()
    assert tuple(row) == (None, None, None, True)


def test_keeps_every_known_kind_and_refuses_another(
    connection: Connection, person: int, posting: int
) -> None:
    for kind in WRITING_KINDS:
        ask(connection, person, posting, kind=f"'{kind}'")

    with pytest.raises(IntegrityError, match="ck_lead_writings_kind_is_known"):
        ask(connection, person, posting, kind="'sonnet'")


def test_keeps_every_known_failure_and_refuses_another(
    connection: Connection, person: int, posting: int
) -> None:
    for code in INTERVIEW_FAILURES:
        ask(connection, person, posting, finished_at="now()", failure=f"'{code}'")

    with pytest.raises(IntegrityError, match="ck_lead_writings_failure_is_known"):
        ask(connection, person, posting, finished_at="now()", failure="'tired'")


def test_a_finished_one_may_have_lost_its_document(
    connection: Connection, person: int, posting: int
) -> None:
    ask(connection, person, posting, finished_at="now()")


@pytest.mark.parametrize(
    "values",
    [
        {"document": "'{}'"},
        {"failure": "'declined'"},
        {"document": "'{}'", "failure": "'declined'", "finished_at": "now()"},
    ],
    ids=["a document and no end", "a failure and no end", "both"],
)
def test_a_document_or_a_failure_is_the_end_of_it(
    connection: Connection, person: int, posting: int, values: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError, match="ck_lead_writings_ends_once"):
        ask(connection, person, posting, **values)
