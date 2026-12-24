"""The leads and the marked jobs say what is written about each, in the statement that lists them.

Each test is of either kind, a brief and a tailored resume, and sees that neither is taken
for the other.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from planted_briefs import asked_for, lead
from planted_leads import Planted, Reader, client_for
from sqlalchemy import event
from sqlalchemy.engine import Engine

from job_board.briefs.limits import STALE_AFTER as BRIEF_STALE_AFTER
from job_board.tailoring.limits import STALE_AFTER as RESUME_STALE_AFTER
from job_board.writing_kinds import WritingKind

STALE_AFTER = {"brief": BRIEF_STALE_AFTER, "resume": RESUME_STALE_AFTER}
A_MINUTE = 60


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@dataclass
class Listed:
    """What the lists say of one kind; of the other, planted by no test here, they say no."""

    kind: WritingKind

    def of(self, one: dict[str, Any]) -> bool:
        other = {"brief": "resume", "resume": "brief"}[self.kind]
        assert one[f"has_{other}"] is False
        return bool(one[f"has_{self.kind}"])

    async def leads(self, client: httpx.AsyncClient, reader: Reader) -> dict[int, bool]:
        answer = await client.post("/leads/search", json={}, headers=reader.headers)
        return {one["posting_id"]: self.of(one) for one in answer.json()["leads"]}

    async def marks(self, client: httpx.AsyncClient, reader: Reader, kind: str) -> dict[int, bool]:
        answer = await client.get("/marks", params={"kind": kind}, headers=reader.headers)
        return {one["posting_id"]: self.of(one) for one in answer.json()["marks"]}


@pytest.fixture(params=["brief", "resume"])
def listed(request: pytest.FixtureRequest) -> Listed:
    return Listed(request.param)


@pytest.mark.parametrize(
    ("tries", "has_one"),
    [
        ([], False),
        ([{"seconds_ago": 60}], True),
        ([{"seconds_ago": 5, "finished": False}], True),  # its button shows how it goes
        ([{"seconds_ago": 60}, {"seconds_ago": 5, "failure": "refused"}], True),
        ([{"seconds_ago": 5, "failure": "refused"}], False),
        ([{"finished": False}], False),  # too long ago to be running still
    ],
)
async def test_a_job_has_one_once_it_is_written_or_being_written(
    planted: Planted, listed: Listed, tries: list[dict[str, Any]], has_one: bool
) -> None:
    reader = planted.person()
    job, other = lead(planted, reader), lead(planted, reader, title="Harbour Engineer")
    too_long_ago = STALE_AFTER[listed.kind].total_seconds() + A_MINUTE
    for one in tries:
        asked_for(planted, reader, job, kind=listed.kind, **{"seconds_ago": too_long_ago, **one})

    async with client_for(planted.database_url) as client:
        assert await listed.leads(client, reader) == {job: has_one, other: False}
        for kind in ("applied", "passed"):
            made = await client.put(f"/marks/{job}", json={"kind": kind}, headers=reader.headers)
            assert listed.of(made.json()) is has_one
            assert await listed.marks(client, reader, kind) == {job: has_one}
            await client.delete(f"/marks/{job}", headers=reader.headers)


async def test_one_is_its_jobs_on_every_board_and_no_other_persons(
    planted: Planted, listed: Listed
) -> None:
    reader, someone = planted.person(), planted.person()
    shown, twin = lead(planted, reader), planted.posting(source="lever")
    planted.score(someone, shown)
    asked_for(planted, reader, twin, seconds_ago=60, kind=listed.kind)

    async with client_for(planted.database_url) as client:
        assert await listed.leads(client, reader) == {shown: True}
        assert await listed.leads(client, someone) == {shown: False}


async def test_a_page_asks_what_is_written_once_and_not_once_a_job(
    planted: Planted, listed: Listed
) -> None:
    reader = planted.person()
    jobs = [lead(planted, reader, title=f"Engineer {number}") for number in range(4)]
    asked_for(planted, reader, jobs[0], seconds_ago=60, kind=listed.kind)
    statements: list[str] = []

    def keep(_connection: object, _cursor: object, statement: str, *_rest: object) -> None:
        if "lead_writings" in statement:
            statements.append(statement)

    async with client_for(planted.database_url) as client:
        for job in jobs[:2]:
            await client.put(f"/marks/{job}", json={"kind": "applied"}, headers=reader.headers)
        event.listen(Engine, "before_cursor_execute", keep)
        try:
            assert await listed.leads(client, reader) == dict.fromkeys(jobs[2:], False)
            marked = await listed.marks(client, reader, "applied")
        finally:
            event.remove(Engine, "before_cursor_execute", keep)

    assert marked == {jobs[0]: True, jobs[1]: False}
    assert len(statements) == 2
