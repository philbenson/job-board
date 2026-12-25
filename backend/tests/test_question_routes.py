"""``/questions``: what a person may ask, what is refused, and what the answers say."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langchain_core.messages import AIMessage
from planted_leads import Planted, Reader
from planted_questions import KEY, asked_before, question_rows, save_key
from scripted_model import Hold, ScriptedModel, scripted
from settings_for_tests import make_settings

from job_board.app import create_app
from job_board.marks.routes import NO_SUCH_LEAD
from job_board.model_runs import ModelRuns
from job_board.on_request.failures import INTERVIEW_FAILURES
from job_board.on_request.refusals import in_words
from job_board.questions.limits import MAX_QUESTION_LENGTH, QUESTIONS_A_DAY
from job_board.questions.routes import (
    REFUSALS,
    question_model_factory,
)

QUESTION = "Which of my leads are remote?"
NOTHING_ASKED = {"last": None, "left": QUESTIONS_A_DAY, "a_day": QUESTIONS_A_DAY, "next_at": None}


@dataclass
class Service:
    app: FastAPI
    client: httpx.AsyncClient
    model: ScriptedModel
    reader: Reader

    async def ask(self, question: str = QUESTION, **values: Any) -> httpx.Response:
        body = {"question": question, **values}
        return await self.client.post("/questions", json=body, headers=self.reader.headers)

    async def latest(self, reader: Reader | None = None) -> Any:
        headers = (reader or self.reader).headers
        answer = await self.client.get("/questions/latest", headers=headers)
        assert answer.status_code == 200
        return answer.json()

    async def settled(self) -> None:
        runs: ModelRuns = self.app.state.model_runs
        await runs.settle()


@asynccontextmanager
async def question_service(database_url: str, reader: Reader) -> AsyncIterator[Service]:
    app = create_app(make_settings(database_url=database_url))
    model = scripted()

    def built_on(key: str) -> nullcontext[ScriptedModel]:
        assert key == KEY
        return nullcontext(model)

    app.dependency_overrides[question_model_factory] = lambda: built_on
    app.state.model_runs = ModelRuns(grace_seconds=0.1)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield Service(app, client, model, reader)


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@pytest.fixture
def reader(planted: Planted) -> Reader:
    """A person with a working key."""
    reader = planted.person()
    save_key(planted, reader)
    return reader


@pytest.fixture
async def service(planted: Planted, reader: Reader) -> AsyncIterator[Service]:
    async with question_service(planted.database_url, reader) as service:
        yield service


async def test_a_question_is_taken_as_running_and_read_again_with_its_answer(
    service: Service, planted: Planted
) -> None:
    assert await service.latest() == NOTHING_ASKED
    job = planted.posting(title="Staff Engineer", company="Example Works", source="jobicy")
    planted.score(service.reader, job)
    held = Hold(AIMessage(f"[lead {job}] is."))
    service.model.script.append(held)

    asked = await service.ask(f"  {QUESTION}\r\n", about=job)

    about = {
        "posting_id": job,
        "title": "Staff Engineer",
        "company": "Example Works",
        "url": "https://boards.example.com/jobs/1",
        "source": "jobicy",
    }
    assert asked.status_code == 202
    body = asked.json()
    asked_at = body["last"].pop("asked_at")
    assert body == {
        "last": {
            "question": QUESTION,
            "about": about,
            "running": True,
            "answer": None,
            "failure": None,
        },
        "left": QUESTIONS_A_DAY - 1,
        "a_day": QUESTIONS_A_DAY,
        "next_at": None,
    }
    await held.reached.wait()
    held.released.set()
    await service.settled()

    last = (await service.latest())["last"]
    assert last == {
        **body["last"],
        "asked_at": asked_at,
        "running": False,
        "answer": [{"lead": about}, {"text": " is."}],
    }


async def test_a_second_question_waits_for_the_first_and_then_starts_afresh(
    service: Service,
) -> None:
    held = Hold(AIMessage("None."))
    service.model.script.append(held)
    assert (await service.ask()).status_code == 202
    await held.reached.wait()

    refused = await service.ask("And in Porto?")

    assert (refused.status_code, refused.json()) == (409, {"detail": REFUSALS.still_running})
    held.released.set()
    await service.settled()
    service.model.script.append(AIMessage("One."))
    assert (await service.ask("And in Porto?")).status_code == 202
    await service.settled()
    first, second = service.model.requests
    assert len(second) == len(first)  # nothing of the first goes with it
    assert (await service.latest())["last"]["answer"] == [{"text": "One."}]


@pytest.mark.parametrize("failure", [None, "rejected"])
async def test_without_a_working_key_nothing_is_asked_or_kept(
    planted: Planted, failure: str | None
) -> None:
    keyless = planted.person()
    if failure is not None:
        save_key(planted, keyless, failure=failure)
    async with question_service(planted.database_url, keyless) as service:
        refused = await service.ask()

        assert (refused.status_code, refused.json()) == (409, {"detail": REFUSALS.no_working_key})
        assert await service.latest() == NOTHING_ASKED


async def test_a_question_about_another_persons_lead_is_not_found(
    service: Service, planted: Planted
) -> None:
    theirs = planted.posting()
    planted.score(planted.person(), theirs)

    for job in (theirs, theirs + 1000):
        refused = await service.ask(about=job)
        assert (refused.status_code, refused.json()) == (404, {"detail": NO_SUCH_LEAD})
    assert await service.latest() == NOTHING_ASKED


def test_a_question_may_be_as_long_as_the_page_lets_one_be() -> None:
    """The page has its own copy, which its tests hold to the same figure."""
    assert MAX_QUESTION_LENGTH == 500


@pytest.mark.parametrize(
    ("body", "place"),
    [
        ({"question": " \n"}, ["body", "question"]),
        ({"question": "x" * (MAX_QUESTION_LENGTH + 1)}, ["body", "question"]),
        ({"question": "Which\x00 ones?"}, ["body", "question"]),
        ({"question": QUESTION, "about": 0}, ["body", "about"]),
        ({"question": QUESTION, "person_id": 1}, ["body"]),
        ({}, ["body", "question"]),
    ],
)
async def test_what_breaks_a_rule_is_refused_quoting_nothing(
    service: Service, body: dict[str, Any], place: list[str]
) -> None:
    refused = await service.client.post("/questions", json=body, headers=service.reader.headers)

    assert refused.status_code == 422
    (problem,) = refused.json()["detail"]
    assert problem["loc"] == place
    assert set(problem) == {"type", "loc", "msg"}
    assert await service.latest() == NOTHING_ASKED


async def test_past_the_days_limit_the_refusal_says_when_the_next_may_be_asked(
    service: Service, planted: Planted
) -> None:
    for number in range(QUESTIONS_A_DAY):
        asked_before(planted, service.reader, seconds_ago=20.5 * 3600 - number)

    refused = await service.ask()

    assert refused.status_code == 429
    assert "You can ask the next in 3 hours and 30 minutes." in refused.json()["detail"]
    latest = await service.latest()
    assert (latest["left"], latest["next_at"] is None) == (0, False)
    assert service.model.requests == []


@pytest.mark.parametrize(
    ("wait", "said"),
    [
        (timedelta(seconds=-5), "1 minute"),  # the two clocks differ, or it has just come
        (timedelta(seconds=61), "2 minutes"),
        (timedelta(hours=1), "1 hour"),
        (timedelta(hours=23, minutes=1), "23 hours and 1 minute"),
    ],
)
def test_the_wait_is_said_in_hours_and_minutes_and_never_too_short(
    wait: timedelta, said: str
) -> None:
    assert in_words(wait) == said


async def test_nobody_reads_another_persons_question(service: Service, planted: Planted) -> None:
    service.model.script.append(AIMessage("Two of them."))
    assert (await service.ask()).status_code == 202
    await service.settled()

    assert await service.latest(planted.person()) == NOTHING_ASKED


async def test_a_service_that_stops_writes_that_the_question_was_cut_off(
    planted: Planted, reader: Reader
) -> None:
    async with question_service(planted.database_url, reader) as service:
        held = Hold(AIMessage("Too late."))
        service.model.script.append(held)
        assert (await service.ask()).status_code == 202
        await held.reached.wait()

    [row] = question_rows(planted, reader)
    assert (row.finished, row.failure) == (True, "interrupted")


def test_the_description_declares_each_route_and_answer() -> None:
    description = create_app(make_settings()).openapi()
    paths, schemas = description["paths"], description["components"]["schemas"]

    assert set(paths["/questions"]) == {"post"}
    assert set(paths["/questions"]["post"]["responses"]) == {
        "202",
        "401",
        "404",
        "409",
        "422",
        "429",
    }
    assert "deleted" in paths["/questions"]["post"]["responses"]["409"]["description"]
    assert set(paths["/questions/latest"]) == {"get"}
    assert set(paths["/questions/latest"]["get"]["responses"]) == {"200", "401"}
    assert schemas["Questions"]["required"] == ["last", "left", "a_day", "next_at"]
    last = schemas["LastQuestion"]
    assert last["required"] == ["question", "about", "asked_at", "running", "answer", "failure"]
    assert last["properties"]["failure"]["anyOf"][0]["enum"] == list(INTERVIEW_FAILURES)
