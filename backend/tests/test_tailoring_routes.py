"""``/leads/{posting_id}/resume``: have one written, read, change and throw away, and refusals."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from planted_briefs import PROFILE, BriefModel, lead, person_ready, save_resume, writing
from planted_leads import Planted, Reader
from planted_questions import KEY, save_key
from planted_resumes import AS_TEXT, DRAFT, OWN, drafted_resume, kept_resumes
from scripted_model import Hold, Openings
from settings_for_tests import make_settings
from sqlalchemy import text
from table_rows import run
from waiting_sessions import another_connection, until_waiting

from job_board.app import create_app
from job_board.model_runs.run_errors import INTERVIEW_FAILURES
from job_board.model_runs.tasks import ModelRuns
from job_board.resumes.text_rules import MAX_RESUME_TEXT_LENGTH
from job_board.tailoring.limits import RESUMES_A_DAY
from job_board.tailoring.routes import (
    CHANGES_NOT_SHOWN,
    NEXT_UNDER_WAY,
    NO_CHECKED_RESUME,
    NOT_SAVED,
    NOT_THROWN_AWAY,
    REFUSALS,
    tailoring_model_factory,
)
from job_board.web.recognized_refusals import NO_SUCH_LEAD

NONE_WRITTEN = {
    "resume": None,
    "running": False,
    "last_asked": None,
    "failure": None,
    "left": RESUMES_A_DAY,
    "a_day": RESUMES_A_DAY,
    "next_at": None,
}


@dataclass
class Service:
    app: FastAPI
    client: httpx.AsyncClient
    model: BriefModel
    reader: Reader

    async def ask(self, posting: int, shown: Any = None) -> httpx.Response:
        body = None if shown is None else named(shown)
        return await self.client.post(
            f"/leads/{posting}/resume", json=body, headers=self.reader.headers
        )

    async def read(self, posting: int) -> httpx.Response:
        return await self.client.get(f"/leads/{posting}/resume", headers=self.reader.headers)

    async def found(self, posting: int) -> Any:
        answer = await self.read(posting)
        assert answer.status_code == 200
        return answer.json()

    async def save(self, posting: int, shown: Any, text: str | None) -> httpx.Response:
        return await self.client.put(
            f"/leads/{posting}/resume/text",
            json={**named(shown), "text": text},
            headers=self.reader.headers,
        )

    async def throw_away(self, posting: int, **named: object) -> httpx.Response:
        return await self.client.delete(
            f"/leads/{posting}/resume",
            params={name: str(value) for name, value in named.items()},
            headers=self.reader.headers,
        )

    async def written(self, posting: int, **fields: Any) -> Any:
        """The resume as it reads once its run has ended."""
        self.model.script.append(drafted_resume(**fields))
        assert (await self.ask(posting)).status_code == 202
        await self.settled()
        return (await self.found(posting))["resume"]

    async def settled(self) -> None:
        runs: ModelRuns = self.app.state.model_runs
        await runs.settle()


def named(resume: Any) -> dict[str, int]:
    """How a page that shows it names it."""
    return {"resume": resume["id"], "edits": resume["edits"]}


@asynccontextmanager
async def resume_service(database_url: str, reader: Reader) -> AsyncIterator[Service]:
    app = create_app(make_settings(database_url=database_url))
    model = writing()
    openings = Openings()

    def built_on(key: str) -> AbstractAsyncContextManager[BriefModel]:
        assert key == KEY
        return openings.of(model)

    app.dependency_overrides[tailoring_model_factory] = lambda: built_on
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
def job(planted: Planted, reader: Reader) -> int:
    return lead(planted, reader)


@pytest.fixture
async def service(planted: Planted, reader: Reader) -> AsyncIterator[Service]:
    async with resume_service(planted.database_url, reader) as service:
        yield service


def refusal(answer: httpx.Response) -> tuple[int, str]:
    return answer.status_code, answer.json()["detail"]


async def test_one_is_taken_as_running_and_read_once_it_is_written(
    service: Service, job: int
) -> None:
    assert await service.found(job) == NONE_WRITTEN
    held = Hold(drafted_resume())
    service.model.script.append(held)

    asked = await service.ask(job)

    number = asked.json()["last_asked"]
    one_fewer = {**NONE_WRITTEN, "last_asked": number, "left": RESUMES_A_DAY - 1}
    assert (asked.status_code, asked.json()) == (202, {**one_fewer, "running": True})
    await held.reached.wait()
    assert refusal(await service.ask(job)) == (409, REFUSALS.still_running)
    held.released.set()
    await service.settled()

    found = await service.found(job)
    assert datetime.fromisoformat(found["resume"].pop("resume_read_at")).tzinfo is not None
    [section] = DRAFT["sections"]
    lines = [{**line, "own_words": False} for line in section["lines"]]
    assert found == {
        **one_fewer,
        "resume": {
            "id": number,
            "source": OWN,
            "contact": [1],
            "sections": [{**section, "lines": lines}],
            "replaced": 0,
            "left_out": 0,
            "headings_replaced": 0,
            "changed": False,
            "text": AS_TEXT,
            "edited": None,
            "edits": 0,
        },
    }


async def test_without_a_working_key_or_a_checked_resume_the_refusal_says_which(
    planted: Planted,
) -> None:
    person = planted.person(PROFILE)
    job = lead(planted, person)
    async with resume_service(planted.database_url, person) as service:
        assert refusal(await service.ask(job)) == (409, REFUSALS.no_working_key)

        save_key(planted, person)
        save_resume(planted, person, checked=False)

        assert refusal(await service.ask(job)) == (409, NO_CHECKED_RESUME)
        assert await service.found(job) == NONE_WRITTEN


async def test_only_ones_own_leads_have_one_to_ask_for_read_change_or_throw_away(
    service: Service, planted: Planted
) -> None:
    owner = person_ready(planted)
    theirs = lead(planted, owner)
    async with resume_service(planted.database_url, owner) as owners:
        kept = await owners.written(theirs)

    for job in (theirs, theirs + 1000):
        for answer in (await service.ask(job), await service.read(job)):
            assert refusal(answer) == (404, NO_SUCH_LEAD)
        assert refusal(await service.save(job, kept, "Mine")) == (409, NOT_SAVED)
        thrown = await service.throw_away(job, **named(kept))
        assert thrown.status_code == 204  # as with none of one's own
    [row] = kept_resumes(planted, owner)
    assert row[:3] == (kept["id"], "Led a team of eight.", None)


async def test_past_the_days_limit_the_refusal_says_when_the_next_may_be_asked(
    service: Service, planted: Planted, job: int
) -> None:
    run(
        planted.database_url,
        "INSERT INTO lead_writings (person_id, posting_id, kind, asked_at, finished_at, failure) "
        "SELECT :person, :posting, 'resume', now() - make_interval(secs => 20.5 * 3600 + n), "
        "now(), 'refused' FROM generate_series(1, :a_day) AS n",
        person=service.reader.id,
        posting=job,
        a_day=RESUMES_A_DAY,
    )

    refused = await service.ask(job)

    assert refused.status_code == 429
    assert "3 hours and 30 minutes." in refused.json()["detail"]
    assert (await service.found(job))["left"] == 0


async def test_their_changes_are_saved_and_undone_and_leave_what_was_written(
    service: Service, job: int
) -> None:
    written = await service.written(job)

    saved = await service.save(job, written, "Mara Quill\r\n\r\n\r\nI know Rust. \n")

    once = {**written, "edited": "Mara Quill\n\nI know Rust.", "edits": 1}
    assert (saved.status_code, saved.json()) == (200, await service.found(job))
    assert saved.json()["resume"] == once
    back = await service.save(job, once, None)
    assert back.json()["resume"] == {**written, "edits": 2}
    assert back.json()["left"] == RESUMES_A_DAY - 1


@pytest.mark.parametrize(
    "body",
    [
        {"text": " \n"},
        {"text": "x" * (MAX_RESUME_TEXT_LENGTH + 1)},
        {"text": "a\x01b"},
        {"text": 4},
        {},
        {"text": "Mine", "resume": None},
        {"text": "Mine", "edits": -1},
        {"text": "Mine", "person_id": 1},
    ],
    ids=["blank", "too long", "a control", "a number", "none", "of none", "-1", "more"],
)
async def test_a_text_that_no_resume_could_have_is_refused_and_not_quoted(
    service: Service, job: int, body: dict[str, Any]
) -> None:
    written = await service.written(job)

    refused = await service.client.put(
        f"/leads/{job}/resume/text",
        json={**named(written), **body},
        headers=service.reader.headers,
    )

    assert refused.status_code == 422
    assert "Mine" not in refused.text
    assert (await service.found(job))["resume"] == written


async def test_an_older_tab_changes_nothing_that_it_does_not_show(
    service: Service, job: int
) -> None:
    written = await service.written(job)
    edited = (await service.save(job, written, "Mine")).json()["resume"]

    assert refusal(await service.save(job, written, "Older")) == (409, NOT_SAVED)
    assert refusal(await service.ask(job)) == (409, CHANGES_NOT_SHOWN)
    assert refusal(await service.ask(job, written)) == (409, CHANGES_NOT_SHOWN)
    thrown = await service.throw_away(job, **named(written))
    assert refusal(thrown) == (409, NOT_THROWN_AWAY)
    assert (await service.found(job))["resume"] == edited

    held = Hold(drafted_resume())
    service.model.script.append(held)
    assert (await service.ask(job, edited)).status_code == 202
    await held.reached.wait()
    assert refusal(await service.save(job, edited, "Mine too")) == (409, NEXT_UNDER_WAY)
    held.released.set()
    await service.settled()
    assert refusal(await service.save(job, edited, "Mine too")) == (409, NOT_SAVED)


async def test_one_thrown_away_is_gone_for_good_and_still_counts_for_the_day(
    service: Service, planted: Planted, job: int
) -> None:
    twin = planted.posting(source="lever")
    edited = (await service.save(job, await service.written(job), "Mine")).json()["resume"]

    for _ in range(2):  # the second finds nothing left to do, and says the same
        assert (await service.throw_away(twin, **named(edited))).status_code == 204
        none = {**NONE_WRITTEN, "last_asked": edited["id"], "left": RESUMES_A_DAY - 1}
        assert await service.found(job) == none


@pytest.mark.parametrize(
    "named",
    [{}, {"resume": 1}, {"edits": 0}, {"resume": 0, "edits": 0}, {"resume": 1, "edits": -1}],
)
async def test_which_one_to_throw_away_has_to_be_said(
    service: Service, job: int, named: dict[str, int]
) -> None:
    assert (await service.throw_away(job, **named)).status_code == 422


async def test_a_save_that_a_deletion_overtakes_saves_nothing_and_says_so(
    service: Service, planted: Planted, reader: Reader, job: int
) -> None:
    written = await service.written(job)
    with another_connection(planted.database_url) as deleting:
        deleting.execute(text("DELETE FROM people WHERE id = :id"), {"id": reader.id})
        saving = asyncio.create_task(service.save(job, written, "Mine"))
        await until_waiting(planted.database_url, deleting)
        deleting.commit()

    assert refusal(await saving) == (409, NOT_SAVED)
    assert kept_resumes(planted, reader) == []


async def test_one_thrown_away_as_its_person_is_deleted_waits_and_ends_neither(
    service: Service, planted: Planted, reader: Reader, job: int
) -> None:
    service.model.script.append(drafted_resume(sections=[]))  # its failure is thrown away too
    assert (await service.ask(job)).status_code == 202
    await service.settled()
    written = await service.written(job)

    with another_connection(planted.database_url) as deleting:
        # In a deadlock it is the deletion that PostgreSQL ends, since it looks first.
        deleting.execute(text("SET LOCAL deadlock_timeout = '100ms'"))
        for reached in (  # the order of a deletion, whose cascade comes to the earlier row first
            "SELECT id FROM people WHERE id = :id FOR UPDATE",
            "SELECT id FROM lead_writings WHERE person_id = :id ORDER BY id LIMIT 1 FOR UPDATE",
        ):
            deleting.execute(text(reached), {"id": reader.id})
        throwing = asyncio.create_task(service.throw_away(job, **named(written)))
        await until_waiting(planted.database_url, deleting)
        deleting.execute(text("DELETE FROM people WHERE id = :id"), {"id": reader.id})
        deleting.commit()

    assert (await throwing).status_code == 204
    assert kept_resumes(planted, reader) == []


def test_the_description_declares_each_route_and_answer() -> None:
    description = create_app(make_settings()).openapi()
    path = description["paths"]["/leads/{posting_id}/resume"]
    text_path = description["paths"]["/leads/{posting_id}/resume/text"]
    schemas = description["components"]["schemas"]

    assert {method: set(route["responses"]) for method, route in path.items()} == {
        "post": {"202", "401", "404", "409", "422", "429"},
        "get": {"200", "401", "404", "422"},
        "delete": {"204", "401", "409", "422"},
    }
    assert set(text_path["put"]["responses"]) == {"200", "401", "404", "409", "422"}
    for route in (path["post"], text_path["put"]):
        assert "deleted" in route["responses"]["409"]["description"]
    found = schemas["ResumeOfJob"]
    assert set(found["required"]) == set(NONE_WRITTEN)
    assert found["properties"]["failure"]["anyOf"][0]["enum"] == list(INTERVIEW_FAILURES)
    resume = schemas["WrittenResume"]
    assert set(resume["required"]) == set(resume["properties"])
    assert schemas["TheirText"]["required"] == ["resume", "edits", "text"]
