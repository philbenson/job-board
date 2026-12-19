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


def new_person(connection: Connection) -> int:
    person_id: int = connection.execute(
        text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
        {"user": f"user_{secrets.token_hex(12)}"},
    ).scalar_one()
    return person_id


def add_weights(
    connection: Connection,
    person: int,
    fit: int = 35,
    newness: int = 25,
    pay: int = 15,
    place: int = 15,
) -> None:
    connection.execute(
        text(
            "INSERT INTO lead_weights (person_id, fit, newness, pay, place) "
            "VALUES (:person, :fit, :newness, :pay, :place)"
        ),
        {"person": person, "fit": fit, "newness": newness, "pay": pay, "place": place},
    )


def count_of(connection: Connection, person: int) -> int:
    count: int = connection.execute(
        text("SELECT count(*) FROM lead_weights WHERE person_id = :person"), {"person": person}
    ).scalar_one()
    return count


@pytest.mark.parametrize("weights", [(0, 0, 0, 1), (100, 100, 100, 100)])
def test_keeps_weights_whatever_they_add_to(
    connection: Connection, weights: tuple[int, int, int, int]
) -> None:
    person = new_person(connection)
    add_weights(connection, person, *weights)
    assert count_of(connection, person) == 1


@pytest.mark.parametrize("part", ["fit", "newness", "pay", "place"])
@pytest.mark.parametrize("weight", [-1, 101])
def test_refuses_a_weight_outside_0_to_100(connection: Connection, part: str, weight: int) -> None:
    with pytest.raises(IntegrityError, match="ck_lead_weights_each_from_0_to_100"):
        add_weights(connection, new_person(connection), **{part: weight})


def test_refuses_weights_that_are_all_zero(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="ck_lead_weights_not_all_zero"):
        add_weights(connection, new_person(connection), 0, 0, 0, 0)


def test_holds_one_row_per_person_which_goes_with_them(connection: Connection) -> None:
    person = new_person(connection)
    add_weights(connection, person)
    with connection.begin_nested() as again, pytest.raises(IntegrityError, match="pk_lead_weights"):
        try:
            add_weights(connection, person)
        finally:
            again.rollback()
    connection.execute(text("DELETE FROM people WHERE id = :id"), {"id": person})
    assert count_of(connection, person) == 0
