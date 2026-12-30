"""The tables behind the filters: one list per person, and one drop per person and posting."""

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from table_rows import new_person, new_posting


def add(connection: Connection) -> tuple[int, int]:
    """A person with a list, a posting, and that posting dropped for them."""
    person = new_person(connection)
    posting = new_posting(connection)
    connection.execute(
        text("INSERT INTO filter_words (person_id, words) VALUES (:person, '{sales}')"),
        {"person": person},
    )
    drop(connection, person, posting)
    return person, posting


def drop(connection: Connection, person: int, posting: int, kind: str = "word") -> None:
    connection.execute(
        text(
            "INSERT INTO dropped_postings (person_id, posting_id, kind, word) "
            "VALUES (:person, :posting, :kind, 'sales')"
        ),
        {"person": person, "posting": posting, "kind": kind},
    )


def rows_of(connection: Connection, table: str, person: int) -> int:
    found: int = connection.execute(
        text(f"SELECT count(*) FROM {table} WHERE person_id = :person"), {"person": person}
    ).scalar_one()
    return found


def test_a_posting_is_dropped_once_for_a_person(connection: Connection) -> None:
    person, posting = add(connection)

    with pytest.raises(IntegrityError, match="pk_dropped_postings"):
        drop(connection, person, posting)


def test_a_drop_of_an_unknown_kind_is_refused(connection: Connection) -> None:
    person, posting = add(connection)
    connection.execute(text("DELETE FROM dropped_postings WHERE person_id = :p"), {"p": person})

    with pytest.raises(IntegrityError, match="ck_dropped_postings_kind"):
        drop(connection, person, posting, kind="seniority")


def test_a_drop_goes_with_its_posting_and_both_go_with_the_person(connection: Connection) -> None:
    person, posting = add(connection)
    connection.execute(text("DELETE FROM postings WHERE id = :id"), {"id": posting})
    assert rows_of(connection, "dropped_postings", person) == 0
    assert rows_of(connection, "filter_words", person) == 1

    person, _ = add(connection)
    connection.execute(text("DELETE FROM people WHERE id = :id"), {"id": person})
    assert rows_of(connection, "dropped_postings", person) == 0
    assert rows_of(connection, "filter_words", person) == 0
