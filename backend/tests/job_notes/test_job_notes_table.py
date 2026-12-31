"""The table of what people keep beside a job: one row for a person and posting."""

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from table_rows import new_person, new_posting


def add(connection: Connection, person: int, posting: int, **said: object) -> None:
    names = "".join(f", {name}" for name in said)
    values = "".join(f", :{name}" for name in said)
    connection.execute(
        text(f"INSERT INTO job_notes (person_id, posting_id{names}) VALUES (:p, :j{values})"),
        {"p": person, "j": posting, **said},
    )


def notes_of(connection: Connection, person: int) -> int:
    counted = text("SELECT count(*) FROM job_notes WHERE person_id = :person")
    found: int = connection.execute(counted, {"person": person}).scalar_one()
    return found


def test_a_person_has_one_note_on_a_posting(connection: Connection) -> None:
    person, posting = new_person(connection), new_posting(connection)
    add(connection, person, posting, note="Ask about the tide.")
    with pytest.raises(IntegrityError, match="uq_job_notes_person_id"):
        add(connection, person, posting, own_fit=4)


@pytest.mark.parametrize("goes", ["people", "postings"])
def test_a_note_goes_with_its_person_and_with_its_posting(
    connection: Connection, goes: str
) -> None:
    person, posting = new_person(connection), new_posting(connection)
    add(connection, person, posting, note="Ask about the tide.")
    gone = {"people": person, "postings": posting}[goes]
    connection.execute(text(f"DELETE FROM {goes} WHERE id = :id"), {"id": gone})
    assert notes_of(connection, person) == 0


@pytest.mark.parametrize(
    ("said", "refusal"),
    [
        ({"own_fit": 6}, "own_fit_on_the_scale"),
        ({"own_fit": 0}, "own_fit_on_the_scale"),
        ({"pay_to_ask": 0}, "pay_within_the_limit"),
        ({"pay_asked": 10_000_001}, "pay_within_the_limit"),
        ({"posted_pay_low": 0}, "pay_within_the_limit"),
        ({"posted_pay_high": 10_000_001}, "pay_within_the_limit"),
        ({"posted_pay_low": 2, "posted_pay_high": 1}, "posted_pay_in_order"),
        ({"office_days": 6}, "office_days_in_a_week"),
    ],
)
def test_a_number_that_cannot_be_is_refused(
    connection: Connection, said: dict[str, int], refusal: str
) -> None:
    with pytest.raises(IntegrityError, match=refusal):
        add(connection, new_person(connection), new_posting(connection), **said)
