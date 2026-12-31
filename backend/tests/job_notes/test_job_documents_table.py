"""The table of the documents that people keep beside a job."""

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from table_rows import new_person, new_posting


def add(connection: Connection, person: int, posting: int, kind: str = "notes") -> None:
    connection.execute(
        text(
            "INSERT INTO job_documents (person_id, posting_id, kind, title, text) "
            "VALUES (:person, :posting, :kind, 'Tides', 'High at six.')"
        ),
        {"person": person, "posting": posting, "kind": kind},
    )


def documents_of(connection: Connection, person: int) -> int:
    counted = text("SELECT count(*) FROM job_documents WHERE person_id = :person")
    found: int = connection.execute(counted, {"person": person}).scalar_one()
    return found


@pytest.mark.parametrize("goes", ["people", "postings"])
def test_documents_go_with_their_person_and_with_their_posting(
    connection: Connection, goes: str
) -> None:
    person, posting = new_person(connection), new_posting(connection)
    add(connection, person, posting)
    add(connection, person, posting)
    assert documents_of(connection, person) == 2
    gone = {"people": person, "postings": posting}[goes]
    connection.execute(text(f"DELETE FROM {goes} WHERE id = :id"), {"id": gone})
    assert documents_of(connection, person) == 0


def test_a_kind_that_is_not_in_the_list_is_refused(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="ck_job_documents_kind"):
        add(connection, new_person(connection), new_posting(connection), kind="poem")
