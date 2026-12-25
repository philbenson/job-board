import secrets
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

from job_board.providers.anthropic import MODEL as CHECK_MODEL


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


def new_posting(connection: Connection) -> int:
    posting_id: int = connection.execute(
        text(
            "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
            "first_seen_at, last_seen_at) VALUES ('greenhouse', 'example', :external, "
            "'Engineer', 'https://boards.example.com/1', now(), now(), now()) RETURNING id"
        ),
        {"external": str(secrets.randbelow(10**12))},
    ).scalar_one()
    return posting_id


def add_score(
    connection: Connection,
    person_id: int,
    posting_id: int,
    outcome: str = "scored",
    score: int | None = 4,
    reason: str | None = "A close match.",
) -> None:
    connection.execute(
        text(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
            "VALUES (:person, :posting, :outcome, :score, :reason, :model)"
        ),
        {
            "person": person_id,
            "posting": posting_id,
            "outcome": outcome,
            "score": score,
            "reason": reason,
            "model": CHECK_MODEL,
        },
    )


def scores_of(connection: Connection, person_id: int) -> list[tuple[str, int | None]]:
    rows = connection.execute(
        text("SELECT outcome, score FROM scores WHERE person_id = :person ORDER BY id"),
        {"person": person_id},
    )
    return [(outcome, score) for outcome, score in rows]


def add_detailed(connection: Connection, person_id: int, outcome: str, **details: Any) -> None:
    """A score of a new posting, with these of the columns that hold a rating's details."""
    rated = outcome == "scored"
    names = list(details)
    connection.execute(
        text(
            f"INSERT INTO scores (person_id, posting_id, outcome, score, reason, model, "
            f"{', '.join(names)}) VALUES (:person, :posting, :outcome, :score, :reason, :model, "
            f"{', '.join(f':{name}' for name in names)})"
        ),
        {
            "person": person_id,
            "posting": new_posting(connection),
            "outcome": outcome,
            "score": 4 if rated else None,
            "reason": "A close match." if rated else None,
            "model": CHECK_MODEL,
            **details,
        },
    )


DETAILS: dict[str, Any] = {
    "fit": 82,
    "matches": ["Five years of Go"],
    "gaps": [],
    "pay_ask": 190_000,
    "posted_pay_low": 160_000,
    "posted_pay_high": 200_000,
    "workplace": "hybrid",
    "office_days": 2,
}


def test_keeps_a_score_and_an_unreadable_reply_stamped(connection: Connection) -> None:
    person = new_person(connection)
    add_score(connection, person, new_posting(connection))
    add_score(connection, person, new_posting(connection), "unreadable", None, None)
    assert scores_of(connection, person) == [("scored", 4), ("unreadable", None)]
    stamped = connection.execute(
        text("SELECT bool_and(scored_at IS NOT NULL) FROM scores WHERE person_id = :person"),
        {"person": person},
    ).scalar_one()
    assert stamped is True


def test_rates_a_posting_at_most_once_per_person(connection: Connection) -> None:
    person, posting = new_person(connection), new_posting(connection)
    add_score(connection, person, posting)
    add_score(connection, new_person(connection), posting)  # another person's is their own
    with pytest.raises(IntegrityError, match="uq_scores_person_id_posting_id"):
        add_score(connection, person, posting, "unreadable", None, None)


@pytest.mark.parametrize("score", [0, 6])
def test_takes_a_score_only_from_one_to_five(connection: Connection, score: int) -> None:
    with pytest.raises(IntegrityError, match="ck_scores_score_on_the_scale"):
        add_score(connection, new_person(connection), new_posting(connection), score=score)


def test_takes_only_a_known_outcome(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="ck_scores_outcome"):
        add_score(connection, new_person(connection), new_posting(connection), "skipped")


@pytest.mark.parametrize(
    ("outcome", "score", "reason"),
    [
        ("scored", None, "A close match."),
        ("scored", 4, None),
        ("unreadable", 4, None),
        ("unreadable", None, "A close match."),
    ],
)
def test_holds_a_score_and_reason_exactly_when_the_posting_was_scored(
    connection: Connection, outcome: str, score: int | None, reason: str | None
) -> None:
    with pytest.raises(IntegrityError, match="ck_scores_rated_exactly_when_scored"):
        add_score(
            connection, new_person(connection), new_posting(connection), outcome, score, reason
        )


@pytest.mark.parametrize("table", ["people", "postings"])
def test_goes_when_its_person_or_posting_goes(connection: Connection, table: str) -> None:
    person, posting = new_person(connection), new_posting(connection)
    add_score(connection, person, posting)
    gone = person if table == "people" else posting
    connection.execute(text(f"DELETE FROM {table} WHERE id = :id"), {"id": gone})
    assert scores_of(connection, person) == []


def test_belongs_to_a_person_and_a_posting_that_exist(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="fk_scores_person_id_people"):
        add_score(connection, -1, new_posting(connection))
    connection.rollback()
    with pytest.raises(IntegrityError, match="fk_scores_posting_id_postings"):
        add_score(connection, new_person(connection), -1)


def test_keeps_a_rating_with_every_detail_beside_one_with_none(connection: Connection) -> None:
    person = new_person(connection)
    add_detailed(connection, person, "scored", **DETAILS)
    add_score(connection, person, new_posting(connection))
    rows = connection.execute(
        text(f"SELECT {', '.join(DETAILS)} FROM scores WHERE person_id = :person ORDER BY id"),
        {"person": person},
    )
    assert [tuple(row) for row in rows] == [tuple(DETAILS.values()), (None,) * len(DETAILS)]


@pytest.mark.parametrize(
    ("column", "value", "constraint"),
    [
        ("fit", -1, "fit_out_of_100"),
        ("fit", 101, "fit_out_of_100"),
        ("matches", ["A line"] * 6, "few_matches_and_gaps"),
        ("gaps", ["A line"] * 6, "few_matches_and_gaps"),
        ("matches", [None], "few_matches_and_gaps"),
        ("gaps", [None], "few_matches_and_gaps"),
        ("pay_ask", 0, "pay_within_the_limit"),
        ("pay_ask", 10_000_001, "pay_within_the_limit"),
        ("posted_pay_low", 0, "pay_within_the_limit"),
        ("posted_pay_high", 10_000_001, "pay_within_the_limit"),
        ("workplace", "onsite", "workplace"),
        ("office_days", 0, "office_days_in_a_week"),
        ("office_days", 6, "office_days_in_a_week"),
    ],
)
def test_refuses_a_detail_outside_its_bounds(
    connection: Connection, column: str, value: object, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=f"ck_scores_{constraint}"):
        add_detailed(connection, new_person(connection), "scored", **{column: value})


def test_refuses_posted_pay_with_its_low_above_its_high(connection: Connection) -> None:
    with pytest.raises(IntegrityError, match="ck_scores_posted_pay_in_order"):
        add_detailed(
            connection,
            new_person(connection),
            "scored",
            posted_pay_low=200_000,
            posted_pay_high=160_000,
        )


@pytest.mark.parametrize("column", list(DETAILS))
def test_holds_no_detail_for_an_unreadable_reply(connection: Connection, column: str) -> None:
    with pytest.raises(IntegrityError, match="ck_scores_details_only_when_scored"):
        add_detailed(connection, new_person(connection), "unreadable", **{column: DETAILS[column]})
