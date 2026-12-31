"""``closed`` in ``/leads/search``: the jobs that have closed, in place of the open ones."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from planted_leads import START, Planted, Reader, client_for

CLOSED = datetime(2026, 9, 20, 7, tzinfo=UTC)


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


def closed_job(planted: Planted, reader: Reader, *, score: int = 3, **posting: Any) -> int:
    title = f"Keeper of Lamp {len(planted.postings)}"
    made = planted.posting(**{"title": title, **posting})
    planted.score(reader, made, score=score)
    planted.change(made, closed_at=CLOSED)
    return made


async def search(planted: Planted, reader: Reader, **asked: Any) -> dict[str, Any]:
    async with client_for(planted.database_url) as client:
        response = await client.post("/leads/search", json=asked, headers=reader.headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def found(planted: Planted, reader: Reader, **asked: Any) -> list[int]:
    return [lead["posting_id"] for lead in (await search(planted, reader, **asked))["leads"]]


async def test_a_closed_job_says_when_it_closed_and_an_open_one_that_it_has_not(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    closed = closed_job(planted, reader, score=4)
    open_one = planted.posting(title="Keeper of Bells")
    planted.score(reader, open_one)

    [shown] = (await search(planted, reader, closed=True))["leads"]
    [listed] = (await search(planted, reader))["leads"]

    assert (shown["posting_id"], shown["score"]) == (closed, 4)
    assert datetime.fromisoformat(shown["closed_at"]) == CLOSED
    assert (listed["posting_id"], listed["closed_at"]) == (open_one, None)
    assert (await search(planted, someone, closed=True))["leads"] == []


async def test_the_filters_and_the_order_are_those_of_the_open_ones(planted: Planted) -> None:
    reader = planted.person()
    low = closed_job(planted, reader, score=2, company="Otter Hill", workplace="remote")
    high = closed_job(planted, reader, score=5, location="Boston, MA")
    new = closed_job(planted, reader, score=3, published=START + timedelta(days=9))
    starred = closed_job(planted, reader, score=1)
    planted.star(reader, starred)
    planted.note(reader, low, still_weighing="The move.")

    assert await found(planted, reader, closed=True) == [starred, high, new, low]
    assert await found(planted, reader, closed=True, sort="newest") == [starred, new, high, low]
    assert await found(planted, reader, closed=True, company="otter") == [low]
    assert await found(planted, reader, closed=True, place="Boston") == [high]
    assert await found(planted, reader, closed=True, workplaces=["remote"]) == [low]
    assert await found(planted, reader, closed=True, still_weighing=True) == [low]
    page = await search(planted, reader, closed=True, offset=3)
    assert ([lead["posting_id"] for lead in page["leads"]], page["total"]) == ([low], 4)


async def test_a_closed_job_can_be_starred_noted_on_and_marked_and_is_then_among_the_marks(
    planted: Planted,
) -> None:
    reader = planted.person()
    job = closed_job(planted, reader)
    async with client_for(planted.database_url) as client:
        starred = await client.put(f"/stars/{job}", headers=reader.headers)
        note = await client.get(f"/leads/{job}/note", headers=reader.headers)
        assert (starred.status_code, note.status_code) == (204, 200)
        [lead] = (await search(planted, reader, closed=True))["leads"]
        assert lead["starred"] is True

        made = await client.put(f"/marks/{job}", json={"kind": "applied"}, headers=reader.headers)
        assert made.status_code == 200, made.text

    assert await found(planted, reader, closed=True) == []
