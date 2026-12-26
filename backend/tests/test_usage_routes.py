"""``GET /usage``: what a person's own key was used for lately, and about what that cost."""

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from profile_requests import Someone, client_for
from table_rows import run

from job_board.providers.named import PROVIDERS
from job_board.usage.prices import PRICES

PRICED = "claude-opus-5-5"
NONE_COUNTED = {
    "days": 30,
    "lines": [],
    "estimated_cents": None,
    "some_costs_missing": False,
    "priced_by": [],
    "counted_since": None,
}
BY_ANTHROPIC = {
    "name": "Anthropic",
    "prices_read_on": "2026-12-24",
    "usage_page": "https://platform.claude.com/spending/api-usage",
}
BY_GOOGLE = {
    "name": "Google",
    "prices_read_on": "2026-12-24",
    "usage_page": "https://aistudio.google.com/usage",
}


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


@pytest.fixture
def someone_else(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


async def usage_of(someone: Someone) -> dict[str, Any]:
    async with client_for(someone.database_url) as client:
        response = await client.get("/usage", headers=someone.headers)
    assert response.status_code == 200
    answer: dict[str, Any] = response.json()
    return answer


def count(
    someone: Someone,
    purpose: str,
    *tokens: int,
    model: str = PRICED,
    calls: int = 1,
    days_ago: int = 0,
) -> date:
    """Plants one day's row; the kinds of token are in the order the table has them."""
    plain, read, written, output = tokens
    (row,) = run(
        someone.database_url,
        "INSERT INTO model_usage VALUES (:person, (now() AT TIME ZONE 'UTC')::date - :ago, "
        ":purpose, :model, :calls, :plain, :read, :written, :output) RETURNING day",
        person=someone.person_id(),
        ago=days_ago,
        purpose=purpose,
        model=model,
        calls=calls,
        plain=plain,
        read=read,
        written=written,
        output=output,
    )
    day: date = row.day
    return day


async def test_a_person_nothing_was_counted_for_has_no_lines_no_total_and_no_first_day(
    someone: Someone,
) -> None:
    assert await usage_of(someone) == NONE_COUNTED


async def test_adds_up_the_days_of_each_purpose_and_gives_each_kind_of_token_its_own_price(
    someone: Someone, someone_else: Someone
) -> None:
    await usage_of(someone)
    await usage_of(someone_else)  # each asks once first, which makes their rows
    count(someone, "interview", 0, 0, 0, 100_000)
    count(someone, "scoring", 600_000, 4_000_000, 150_000, 90_000, calls=5, days_ago=1)
    first = count(someone, "scoring", 400_000, 6_000_000, 50_000, 60_000, calls=2, days_ago=8)
    count(someone_else, "interview", 9, 9, 9, 9_000_000, days_ago=20)

    # For a million: $4 as it is, 20 cents read back, $5 kept, $20 written by the model.
    assert await usage_of(someone) == {
        **NONE_COUNTED,
        "lines": [
            {
                "purpose": "scoring",
                "model": PRICED,
                "calls": 7,
                "input_tokens": 1_000_000,
                "cache_read_tokens": 10_000_000,
                "cache_write_tokens": 200_000,
                "output_tokens": 150_000,
                "estimated_cents": 400 + 200 + 100 + 300,
            },
            {
                "purpose": "interview",
                "model": PRICED,
                "calls": 1,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 100_000,
                "estimated_cents": 200,
            },
        ],
        "estimated_cents": 1_200,
        "priced_by": [BY_ANTHROPIC],
        "counted_since": first.isoformat(),
    }


async def test_takes_in_today_and_the_29_days_before_it_and_says_when_counting_began(
    someone: Someone,
) -> None:
    await usage_of(someone)
    today = count(someone, "scoring", 1, 0, 0, 0)
    count(someone, "scoring", 10, 0, 0, 0, days_ago=29)
    first = count(someone, "scoring", 100, 0, 0, 0, days_ago=30)

    answer = await usage_of(someone)
    assert [line["input_tokens"] for line in answer["lines"]] == [11]
    assert answer["counted_since"] == first.isoformat() == (today - timedelta(30)).isoformat()


async def test_a_model_with_no_price_is_counted_last_and_left_out_of_the_total(
    someone: Someone,
) -> None:
    await usage_of(someone)
    count(someone, "scoring", 0, 0, 0, 9_000_000, model="a-model-before", calls=3)
    alone = await usage_of(someone)
    count(someone, "interview", 0, 0, 0, 100_000)
    beside_one_known = await usage_of(someone)

    assert [(line["calls"], line["estimated_cents"]) for line in alone["lines"]] == [(3, None)]
    assert (alone["estimated_cents"], alone["some_costs_missing"]) == (None, True)
    assert [line["model"] for line in beside_one_known["lines"]] == [PRICED, "a-model-before"]
    assert (beside_one_known["estimated_cents"], beside_one_known["some_costs_missing"]) == (
        200,
        True,
    )


async def test_names_each_provider_whose_prices_a_cost_came_from_and_no_other(
    someone: Someone,
) -> None:
    await usage_of(someone)
    count(someone, "questions", 1, 1, 1, 1, model="a-model-before")
    of_none = await usage_of(someone)
    count(someone, "scoring", 1_000_000, 0, 0, 0, model="gemini-4-neon")
    count(someone, "scoring", 1_000_000, 0, 0, 0)
    of_two = await usage_of(someone)

    assert of_none["priced_by"] == []
    assert of_two["priced_by"] == [BY_ANTHROPIC, BY_GOOGLE]
    assert of_two["estimated_cents"] == 400 + 300


async def test_rounds_to_whole_cents_once_and_says_none_for_less_than_one(someone: Someone) -> None:
    await usage_of(someone)
    count(someone, "scoring", 0, 0, 0, 499)  # 0.998 cents
    under_one = await usage_of(someone)
    count(someone, "interview", 0, 0, 0, 751)  # 1.502 cents, and 2.5 in all
    over_one = await usage_of(someone)

    assert (
        [line["estimated_cents"] for line in under_one["lines"]],
        under_one["estimated_cents"],
    ) == (
        [0],
        0,
    )
    assert (
        [line["estimated_cents"] for line in over_one["lines"]],
        over_one["estimated_cents"],
    ) == (
        [2, 0],
        3,
    )


async def test_refuses_a_request_with_no_session(migrated_database_url: str) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.get("/usage")
    assert response.status_code == 401


def test_every_model_asked_on_a_persons_key_has_a_price() -> None:
    assert {provider.model for provider in PROVIDERS.values()} <= PRICES.keys()
