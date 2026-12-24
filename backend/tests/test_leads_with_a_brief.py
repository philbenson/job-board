"""The leads and the marked jobs say which have a brief, in the statement that lists them."""

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from planted_briefs import asked_for, lead
from planted_leads import Planted, Reader, client_for
from sqlalchemy import event
from sqlalchemy.engine import Engine

from job_board.briefs.limits import STALE_AFTER

TOO_OLD_TO_RUN = STALE_AFTER.total_seconds() + 60


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def leads(client: httpx.AsyncClient, reader: Reader) -> dict[int, bool]:
    answer = await client.post("/leads/search", json={}, headers=reader.headers)
    return {one["posting_id"]: one["has_brief"] for one in answer.json()["leads"]}


async def marks(client: httpx.AsyncClient, reader: Reader, kind: str) -> dict[int, bool]:
    answer = await client.get("/marks", params={"kind": kind}, headers=reader.headers)
    return {one["posting_id"]: one["has_brief"] for one in answer.json()["marks"]}


@pytest.mark.parametrize(
    ("tries", "has_one"),
    [
        ([], False),
        ([{"seconds_ago": 60}], True),
        ([{"seconds_ago": 5, "finished": False}], True),  # its button shows how it goes
        ([{"seconds_ago": 60}, {"seconds_ago": 5, "failure": "refused"}], True),
        ([{"seconds_ago": 5, "failure": "refused"}], False),
        ([{"seconds_ago": TOO_OLD_TO_RUN, "finished": False}], False),
    ],
)
async def test_a_job_has_a_brief_once_one_is_written_or_being_written(
    planted: Planted, tries: list[dict[str, Any]], has_one: bool
) -> None:
    reader = planted.person()
    job, other = lead(planted, reader), lead(planted, reader, title="Harbour Engineer")
    for one in tries:
        asked_for(planted, reader, job, **one)

    async with client_for(planted.database_url) as client:
        assert await leads(client, reader) == {job: has_one, other: False}
        for kind in ("applied", "passed"):
            made = await client.put(f"/marks/{job}", json={"kind": kind}, headers=reader.headers)
            assert made.json()["has_brief"] is has_one
            assert await marks(client, reader, kind) == {job: has_one}
            await client.delete(f"/marks/{job}", headers=reader.headers)


async def test_a_brief_is_its_jobs_on_every_board_and_no_other_persons(planted: Planted) -> None:
    reader, someone = planted.person(), planted.person()
    shown, twin = lead(planted, reader), planted.posting(source="lever")
    planted.score(someone, shown)
    asked_for(planted, reader, twin, seconds_ago=60)

    async with client_for(planted.database_url) as client:
        assert await leads(client, reader) == {shown: True}
        assert await leads(client, someone) == {shown: False}


async def test_a_page_asks_about_its_briefs_once_and_not_once_a_job(planted: Planted) -> None:
    reader = planted.person()
    jobs = [lead(planted, reader, title=f"Engineer {number}") for number in range(4)]
    asked_for(planted, reader, jobs[0], seconds_ago=60)
    statements: list[str] = []

    def keep(_connection: object, _cursor: object, statement: str, *_rest: object) -> None:
        if "lead_writings" in statement:
            statements.append(statement)

    async with client_for(planted.database_url) as client:
        for job in jobs[:2]:
            await client.put(f"/marks/{job}", json={"kind": "applied"}, headers=reader.headers)
        event.listen(Engine, "before_cursor_execute", keep)
        try:
            assert await leads(client, reader) == dict.fromkeys(jobs[2:], False)
            assert await marks(client, reader, "applied") == {jobs[0]: True, jobs[1]: False}
        finally:
            event.remove(Engine, "before_cursor_execute", keep)

    assert len(statements) == 2
