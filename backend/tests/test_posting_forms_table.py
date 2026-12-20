"""The table of what postings' application forms ask for: at most one row a posting."""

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


def add_posting(connection: Connection) -> int:
    posting: int = connection.execute(
        text(
            "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
            "first_seen_at, last_seen_at) VALUES ('greenhouse', 'example', :external, "
            "'Harbour Engineer', 'https://boards.example.com/1', now(), now(), now()) "
            "RETURNING id"
        ),
        {"external": str(secrets.randbelow(10**12))},
    ).scalar_one()
    return posting


def add_form(
    connection: Connection, posting: int, written: int | None, long_answers: int | None
) -> None:
    connection.execute(
        text(
            "INSERT INTO posting_forms (posting_id, asked_at, written_answers, long_answers) "
            "VALUES (:posting, now(), :written, :long)"
        ),
        {"posting": posting, "written": written, "long": long_answers},
    )


@pytest.mark.parametrize(
    ("written", "long_answers"), [(0, 0), (1, 0), (1, 1), (4, 2), (None, None)]
)
def test_a_form_holds_both_counts_or_neither(
    connection: Connection, written: int | None, long_answers: int | None
) -> None:
    posting = add_posting(connection)
    add_form(connection, posting, written, long_answers)

    stored = connection.execute(
        text("SELECT written_answers, long_answers FROM posting_forms WHERE posting_id = :id"),
        {"id": posting},
    ).one()
    assert tuple(stored) == (written, long_answers)


@pytest.mark.parametrize(
    ("written", "long_answers", "refused_by"),
    [
        (1, 2, "ck_posting_forms_long_among_written"),
        (0, -1, "ck_posting_forms_long_among_written"),
        (1, None, "ck_posting_forms_counted_together"),
        (None, 0, "ck_posting_forms_counted_together"),
    ],
)
def test_a_form_whose_counts_cannot_be_so_is_refused(
    connection: Connection, written: int | None, long_answers: int | None, refused_by: str
) -> None:
    posting = add_posting(connection)

    with pytest.raises(IntegrityError, match=refused_by):
        add_form(connection, posting, written, long_answers)


def test_a_posting_has_one_form_which_goes_with_it(connection: Connection) -> None:
    posting = add_posting(connection)
    add_form(connection, posting, 1, 0)

    with pytest.raises(IntegrityError, match="pk_posting_forms"), connection.begin_nested():
        add_form(connection, posting, 1, 0)

    connection.execute(text("DELETE FROM postings WHERE id = :id"), {"id": posting})
    left = connection.execute(
        text("SELECT count(*) FROM posting_forms WHERE posting_id = :id"), {"id": posting}
    ).scalar_one()
    assert left == 0
