from collections.abc import Iterator
from typing import Any

import pytest
from profile_requests import REFUSED_BODY, Someone, client_for
from table_rows import run

DEFAULTS = {"fit": 35, "newness": 25, "pay": 15, "place": 15}
CHOSEN = {"fit": 60, "newness": 0, "pay": 100, "place": 7}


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


def stored(someone: Someone) -> list[Any]:
    return run(
        someone.database_url,
        "SELECT fit, newness, pay, place, updated_at FROM lead_weights WHERE person_id = :person",
        person=someone.person_id(),
    )


async def test_answers_the_defaults_without_writing_them(
    someone: Someone, migrated_database_url: str
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.get("/lead-weights", headers=someone.headers)

    assert response.status_code == 200
    assert response.json() == {"weights": DEFAULTS, "defaults": DEFAULTS}
    assert stored(someone) == []


async def test_replaces_all_four_each_save_and_reads_them_back(
    someone: Someone, migrated_database_url: str
) -> None:
    async with client_for(migrated_database_url) as client:
        first = await client.put("/lead-weights", json=DEFAULTS, headers=someone.headers)
        (before,) = stored(someone)
        saved = await client.put("/lead-weights", json=CHOSEN, headers=someone.headers)
        read = await client.get("/lead-weights", headers=someone.headers)

    assert first.status_code == saved.status_code == 200
    assert saved.json() == read.json() == {"weights": CHOSEN, "defaults": DEFAULTS}
    (after,) = stored(someone)
    assert tuple(after)[:4] == tuple(CHOSEN.values())
    assert after.updated_at > before.updated_at


async def test_each_person_reads_and_saves_only_their_own_weights(
    someone: Someone, someone_else: Someone, migrated_database_url: str
) -> None:
    async with client_for(migrated_database_url) as client:
        await client.put("/lead-weights", json=CHOSEN, headers=someone.headers)
        theirs = await client.get("/lead-weights", headers=someone_else.headers)
        await client.put("/lead-weights", json={**DEFAULTS, "fit": 1}, headers=someone_else.headers)
        mine = await client.get("/lead-weights", headers=someone.headers)

    assert theirs.json()["weights"] == DEFAULTS
    assert mine.json()["weights"] == CHOSEN


@pytest.mark.parametrize("value", [-1, 101, 35.0, "35", True, None])
async def test_refuses_a_weight_that_is_not_a_whole_number_from_0_to_100(
    someone: Someone, migrated_database_url: str, value: object
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.put(
            "/lead-weights", json={**DEFAULTS, "pay": value}, headers=someone.headers
        )
        await client.get("/me", headers=someone.headers)  # adds the person's row

    assert response.status_code == 422
    assert [problem["loc"] for problem in response.json()["detail"]] == [["body", "pay"]]
    assert stored(someone) == []


async def test_refuses_weights_that_are_all_zero(
    someone: Someone, migrated_database_url: str
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.put(
            "/lead-weights", json=dict.fromkeys(DEFAULTS, 0), headers=someone.headers
        )

    assert response.status_code == 422
    [problem] = response.json()["detail"]
    assert (problem["loc"], problem["msg"]) == (
        ["body"],
        "Give at least one part a weight above 0",
    )


@pytest.mark.parametrize(
    "body",
    [{"fit": 35, "newness": 25, "pay": 15}, {**DEFAULTS, "employer": 10}],
    ids=["one-missing", "one-unknown"],
)
async def test_refuses_a_body_that_is_not_exactly_the_four(
    someone: Someone, migrated_database_url: str, body: dict[str, int]
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.put("/lead-weights", json=body, headers=someone.headers)
    assert response.status_code == 422


@pytest.mark.parametrize("method", ["GET", "PUT"])
async def test_refuses_a_request_without_a_session_token(
    migrated_database_url: str, method: str
) -> None:
    async with client_for(migrated_database_url) as client:
        response = await client.request(method, "/lead-weights", json=DEFAULTS)
    assert response.status_code == 401
    assert response.content == REFUSED_BODY
