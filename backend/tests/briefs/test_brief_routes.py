"""``/leads/{posting_id}/brief``: write one, read it, throw it away, and what is refused."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from planted_briefs import (
    DRAFT,
    PROFILE,
    BriefModel,
    asked_for,
    brief_rows,
    drafted,
    lead,
    person_ready,
    save_resume,
    writing,
)
from planted_leads import Planted, Reader
from planted_questions import KEY, save_key
from scripted_model import Hold, Openings
from settings_for_tests import make_settings
from sqlalchemy import text
from waiting_sessions import another_connection, until_waiting

from job_board.app import create_app
from job_board.briefs.limits import BRIEFS_A_DAY
from job_board.briefs.routes import (
    LATER_STANDS,
    NO_CHECKED_RESUME,
    REFUSALS,
    brief_model_factory,
)
from job_board.model_runs.tasks import ModelRuns
from job_board.table_codes import RUN_FAILURES
from job_board.web.recognized_refusals import NO_SUCH_LEAD

NONE_WRITTEN = {
    "brief": None,
    "running": False,
    "last_asked": None,
    "failure": None,
    "left": BRIEFS_A_DAY,
    "a_day": BRIEFS_A_DAY,
    "next_at": None,
}


@dataclass
class Service:
    app: FastAPI
    client: httpx.AsyncClient
    model: BriefModel
    reader: Reader

    async def ask(self, posting: int) -> httpx.Response:
        return await self.client.post(f"/leads/{posting}/brief", headers=self.reader.headers)

    async def read(self, posting: int) -> httpx.Response:
        return await self.client.get(f"/leads/{posting}/brief", headers=self.reader.headers)

    async def found(self, posting: int) -> Any:
        answer = await self.read(posting)
        assert answer.status_code == 200
        return answer.json()

    async def throw_away(self, posting: int, brief: int | str | None) -> httpx.Response:
        named = {} if brief is None else {"brief": brief}
        return await self.client.delete(
            f"/leads/{posting}/brief", params=named, headers=self.reader.headers
        )

    async def written(self, posting: int, **fields: Any) -> Any:
        self.model.script.append(drafted(**fields))
        assert (await self.ask(posting)).status_code == 202
        await self.settled()
        return await self.found(posting)

    async def settled(self) -> None:
        runs: ModelRuns = self.app.state.model_runs
        await runs.settle()


@asynccontextmanager
async def brief_service(database_url: str, reader: Reader) -> AsyncIterator[Service]:
    app = create_app(make_settings(database_url=database_url))
    model = writing()
    openings = Openings()

    def built_on(key: str) -> AbstractAsyncContextManager[BriefModel]:
        assert key == KEY
        return openings.of(model)

    app.dependency_overrides[brief_model_factory] = lambda: built_on
    # One test stops the service in the middle of a run, and would wait the whole grace for it.
    app.state.model_runs = ModelRuns(grace_seconds=0.1)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield Service(app, client, model, reader)
    assert openings.still_open == 0


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@pytest.fixture
def reader(planted: Planted) -> Reader:
    return person_ready(planted)


@pytest.fixture
async def service(planted: Planted, reader: Reader) -> AsyncIterator[Service]:
    async with brief_service(planted.database_url, reader) as service:
        yield service


async def test_a_brief_is_taken_as_running_and_read_once_it_is_written(
    service: Service, planted: Planted
) -> None:
    job = lead(planted, service.reader)
    assert await service.found(job) == NONE_WRITTEN
    held = Hold(drafted())
    service.model.script.append(held)

    asked = await service.ask(job)

    [(number, *_)] = brief_rows(planted, service.reader)
    one_fewer = {**NONE_WRITTEN, "last_asked": number, "left": BRIEFS_A_DAY - 1}
    assert (asked.status_code, asked.json()) == (202, {**one_fewer, "running": True})
    await held.reached.wait()
    assert await service.found(job) == asked.json()
    held.released.set()
    await service.settled()

    found = await service.found(job)
    assert datetime.fromisoformat(found["brief"].pop("posting_read_at")).tzinfo is not None
    fits = [
        {**fit, "found_in": place}
        for fit, place in zip(DRAFT["fits"], ("resume", "profile"), strict=True)
    ]
    assert found == {
        **one_fewer,
        "brief": {**DRAFT, "id": number, "fits": fits, "dropped": 0, "changed": False},
    }


async def test_the_next_waits_for_the_one_being_written_whichever_job_it_is_about(
    service: Service, planted: Planted
) -> None:
    job, another = (lead(planted, service.reader, title=title) for title in ("One", "Another"))
    held = Hold(drafted())
    service.model.script.append(held)
    assert (await service.ask(job)).status_code == 202
    await held.reached.wait()

    for about in (job, another):
        refused = await service.ask(about)
        assert (refused.status_code, refused.json()) == (409, {"detail": REFUSALS.still_running})
    held.released.set()
    await service.settled()
    assert (await service.written(another))["brief"]["job"] == DRAFT["job"]


async def test_without_a_working_key_or_a_checked_resume_the_refusal_says_which(
    planted: Planted,
) -> None:
    person = planted.person(PROFILE)
    job = lead(planted, person)
    async with brief_service(planted.database_url, person) as service:
        keyless = await service.ask(job)
        assert (keyless.status_code, keyless.json()) == (409, {"detail": REFUSALS.no_working_key})

        save_key(planted, person)
        save_resume(planted, person, checked=False)
        unchecked = await service.ask(job)

        assert (unchecked.status_code, unchecked.json()) == (409, {"detail": NO_CHECKED_RESUME})
        assert await service.found(job) == NONE_WRITTEN
        assert service.model.requests == []


async def test_only_ones_own_leads_have_a_brief_to_ask_for_read_or_throw_away(
    service: Service, planted: Planted
) -> None:
    owner = planted.person()
    theirs = lead(planted, owner)
    kept = asked_for(planted, owner, theirs, seconds_ago=60)

    for job in (theirs, theirs + 1000):
        for answer in (await service.ask(job), await service.read(job)):
            assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_LEAD})
        thrown = await service.throw_away(job, kept)
        assert thrown.status_code == 204  # as when they have none of their own
    assert [row[:3] for row in brief_rows(planted, owner)] == [(kept, theirs, "An earlier brief.")]


async def test_a_boards_posting_that_nobody_rated_has_a_brief_for_whoever_added_its_job_alone(
    service: Service, planted: Planted
) -> None:
    planted.posting(owner=service.reader)
    listed = planted.posting()

    assert (await service.written(listed))["brief"] is not None

    someone = person_ready(planted)
    async with brief_service(planted.database_url, someone) as theirs:
        refused = await theirs.ask(listed)
        await theirs.settled()
        assert (refused.status_code, refused.json()) == (404, {"detail": NO_SUCH_LEAD})
        assert theirs.model.requests == []


async def test_past_the_days_limit_the_refusal_says_when_the_next_may_be_asked(
    service: Service, planted: Planted
) -> None:
    job = lead(planted, service.reader)
    for number in range(BRIEFS_A_DAY):
        asked_for(planted, service.reader, job, seconds_ago=20.5 * 3600 - number, failure="refused")

    refused = await service.ask(job)

    assert refused.status_code == 429
    assert "You can ask for the next in 3 hours and 30 minutes." in refused.json()["detail"]
    found = await service.found(job)
    assert (found["left"], found["next_at"] is None, found["failure"]) == (0, False, "refused")
    assert service.model.requests == []


async def test_a_brief_thrown_away_is_gone_for_good_and_still_counts_for_the_day(
    service: Service, planted: Planted
) -> None:
    job = lead(planted, service.reader)
    twin = planted.posting(source="lever")
    number = (await service.written(job))["brief"]["id"]
    assert (await service.found(twin))["brief"]["id"] == number

    for _ in range(2):  # the second finds nothing left to do, and answers the same
        assert (await service.throw_away(twin, number)).status_code == 204
        none = {**NONE_WRITTEN, "last_asked": number, "left": BRIEFS_A_DAY - 1}
        assert await service.found(job) == none


async def test_a_later_brief_than_the_one_named_stands_and_the_refusal_says_so(
    service: Service, planted: Planted
) -> None:
    job = lead(planted, service.reader)
    first = (await service.written(job))["brief"]["id"]
    second = await service.written(job, job=["The second."])

    refused = await service.throw_away(job, first)

    assert (refused.status_code, refused.json()) == (409, {"detail": LATER_STANDS})
    assert await service.found(job) == second


async def test_a_brief_is_thrown_away_only_once_the_persons_own_row_is_free(
    service: Service, planted: Planted
) -> None:
    job = lead(planted, service.reader)
    number = (await service.written(job))["brief"]["id"]

    with another_connection(planted.database_url) as holding:
        person = {"id": service.reader.id}
        holding.execute(text("SELECT id FROM people WHERE id = :id FOR UPDATE"), person)
        throwing = asyncio.create_task(service.throw_away(job, number))
        await until_waiting(planted.database_url, holding)
        holding.execute(  # refused if the one that waits had taken the brief's row already
            text("SELECT id FROM lead_writings WHERE person_id = :id FOR UPDATE NOWAIT"), person
        )
        holding.rollback()

    assert (await throwing).status_code == 204
    assert (await service.found(job))["brief"] is None


@pytest.mark.parametrize("number", [None, "0", "-1", "x", str(2**63)])
async def test_which_brief_to_throw_away_has_to_be_said(
    service: Service, planted: Planted, number: str | None
) -> None:
    job = lead(planted, service.reader)
    stands = await service.written(job)

    assert (await service.throw_away(job, number)).status_code == 422
    assert await service.found(job) == stands


async def test_a_service_that_stops_writes_that_the_brief_was_cut_off(
    planted: Planted, reader: Reader
) -> None:
    job = lead(planted, reader)
    async with brief_service(planted.database_url, reader) as service:
        held = Hold(drafted())
        service.model.script.append(held)
        assert (await service.ask(job)).status_code == 202
        await held.reached.wait()

    [row] = brief_rows(planted, reader)
    assert row[2:] == (None, True, "interrupted")


@pytest.mark.parametrize("posting", ["0", "-1", "x", str(2**63)])
async def test_a_posting_no_row_could_have_is_refused(service: Service, posting: str) -> None:
    for method in ("POST", "GET", "DELETE"):
        answer = await service.client.request(
            method,
            f"/leads/{posting}/brief",
            params={"brief": 1} if method == "DELETE" else None,
            headers=service.reader.headers,
        )
        assert answer.status_code == 422, method


def test_the_description_declares_each_route_and_answer() -> None:
    description = create_app(make_settings()).openapi()
    path, schemas = description["paths"]["/leads/{posting_id}/brief"], description["components"]

    assert {method: set(route["responses"]) for method, route in path.items()} == {
        "post": {"202", "401", "404", "409", "422", "429"},
        "get": {"200", "401", "404", "422"},
        "delete": {"204", "401", "409", "422"},
    }
    assert [(asked["name"], asked["required"]) for asked in path["delete"]["parameters"]] == [
        ("posting_id", True),
        ("brief", True),
    ]
    assert "deleted" in path["post"]["responses"]["409"]["description"]
    found = schemas["schemas"]["BriefOfJob"]
    assert set(found["required"]) == set(NONE_WRITTEN)
    assert found["properties"]["failure"]["anyOf"][0]["enum"] == list(RUN_FAILURES)
    brief = schemas["schemas"]["WrittenBrief"]
    assert set(brief["required"]) == {*DRAFT, "id", "dropped", "posting_read_at", "changed"}
