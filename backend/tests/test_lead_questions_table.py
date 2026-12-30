"""The table of the questions a person asked about their leads."""

from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from table_rows import new_person, new_posting

from job_board.model_runs.run_errors import INTERVIEW_FAILURES


@pytest.fixture
def person(connection: Connection) -> int:
    return new_person(connection)


def ask(connection: Connection, person: int, **values: str) -> int:
    """A question of the person's; ``values`` are written as SQL, over an unfinished row's."""
    row = {"question": "'Which of these pay the most?'", **values}
    made: int = connection.execute(
        text(
            f"INSERT INTO lead_questions (person_id, {', '.join(row)}) "
            f"VALUES (:person, {', '.join(row.values())}) RETURNING id"
        ),
        {"person": person},
    ).scalar_one()
    return made


def test_a_question_starts_unfinished_and_stamped(connection: Connection, person: int) -> None:
    asked = ask(connection, person)

    row = connection.execute(
        text(
            "SELECT answer, about_posting_id, finished_at, failure, asked_at IS NOT NULL "
            "FROM lead_questions WHERE id = :id"
        ),
        {"id": asked},
    ).one()
    assert tuple(row) == (None, None, None, None, True)


def test_keeps_every_known_failure_and_refuses_another(connection: Connection, person: int) -> None:
    for code in INTERVIEW_FAILURES:
        ask(connection, person, finished_at="now()", failure=f"'{code}'")

    with pytest.raises(IntegrityError, match="ck_lead_questions_failure_is_known"):
        ask(connection, person, finished_at="now()", failure="'tired'")


@pytest.mark.parametrize(
    ("values", "broken"),
    [
        ({"answer": "'[]'"}, "ck_lead_questions_ends_once"),
        ({"failure": "'declined'"}, "ck_lead_questions_ends_once"),
        (
            {"answer": "'[]'", "failure": "'declined'", "finished_at": "now()"},
            "ck_lead_questions_ends_once",
        ),
    ],
    ids=["an answer and no end", "a failure and no end", "both"],
)
def test_an_answer_or_a_failure_is_the_end_of_a_question(
    connection: Connection, person: int, values: dict[str, Any], broken: str
) -> None:
    with pytest.raises(IntegrityError, match=broken):
        ask(connection, person, **values)


def test_a_question_outlives_the_posting_it_was_about(connection: Connection, person: int) -> None:
    posting = new_posting(connection)
    asked = ask(connection, person, about_posting_id=str(posting))

    connection.execute(text("DELETE FROM postings WHERE id = :id"), {"id": posting})

    row = connection.execute(
        text("SELECT question, about_posting_id FROM lead_questions WHERE id = :id"), {"id": asked}
    ).one()
    assert tuple(row) == ("Which of these pay the most?", None)
