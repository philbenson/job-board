"""The leads and the marked jobs say what is written about each, in the statement that lists them.

Each test is of every kind, and sees that none is taken for another.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import httpx
import pytest
from module_imports import SOURCE
from planted_briefs import asked_for, lead
from planted_leads import Planted, Reader, client_for
from pydantic import BaseModel
from sqlalchemy import event
from sqlalchemy.engine import Engine

from job_board.leads.listed_writings import STALE_AFTER
from job_board.leads.listing import ListedLead
from job_board.marks.reading import Mark
from job_board.table_codes import WRITING_KINDS, WritingKind
from job_board.writings.store import Writing

A_MINUTE = 60


@pytest.mark.parametrize(
    ("answer", "file"), [(ListedLead, "leads/listing.py"), (Mark, "marks/reading.py")]
)
def test_the_lists_say_of_each_kind_whether_a_job_has_one(
    answer: type[BaseModel], file: str
) -> None:
    said = {name.removeprefix("has_") for name in answer.model_fields if name.startswith("has_")}
    assert said == set(WRITING_KINDS), (
        f"{answer.__name__} in {file} needs a field has_<kind> for each of WRITING_KINDS, and no "
        "other: write it by the ones there are, with its description, and make the API's "
        "description and the web app's types again. A field that says something else of a job "
        "takes a name that does not begin with has_"
    )


def test_the_lists_wait_for_a_try_as_long_as_it_may_run() -> None:
    limits = {
        found.code: found.stale_after
        for path in SOURCE.glob("*/asking.py")
        for found in vars(import_module(f"job_board.{path.parent.name}.asking")).values()
        if isinstance(found, Writing)
    }
    assert set(limits) == set(WRITING_KINDS), (
        "each of WRITING_KINDS needs one Writing, in the asking.py of the package that writes it"
    )
    assert limits == STALE_AFTER, (
        "STALE_AFTER in leads/listed_writings.py needs a line for each of WRITING_KINDS, with the "
        "limit that the Writing in its package's asking.py has: a kind with no line there is one "
        "the lists never ask about"
    )


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@dataclass
class Listed:
    """What the lists say of one kind; of the others, planted by no test here, they say no."""

    kind: WritingKind

    def of(self, one: dict[str, Any]) -> bool:
        for other in set(WRITING_KINDS) - {self.kind}:
            assert one[f"has_{other}"] is False
        return bool(one[f"has_{self.kind}"])

    async def leads(self, client: httpx.AsyncClient, reader: Reader) -> dict[int, bool]:
        answer = await client.post("/leads/search", json={}, headers=reader.headers)
        return {one["posting_id"]: self.of(one) for one in answer.json()["leads"]}

    async def marks(self, client: httpx.AsyncClient, reader: Reader, kind: str) -> dict[int, bool]:
        answer = await client.get("/marks", params={"kind": kind}, headers=reader.headers)
        return {one["posting_id"]: self.of(one) for one in answer.json()["marks"]}


@pytest.fixture(params=WRITING_KINDS)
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
