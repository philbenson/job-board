"""Every request the service makes of a provider, whole, held to the file beside this one.

Each use asks through the code the service runs, and its real client answers to
a local server or a fake transport. A request is held to the last character of
its body, the order of its fields included, since a prompt that has changed is
not read from the provider's cache; and to every header, but for the values that
say which computer sent it.

A change meant to alter what is sent rewrites the file, to be read in the diff:
``WRITE_WHAT_IS_SENT=1 uv run pytest tests/test_what_a_provider_is_sent.py``.
"""

import json
import os
from collections.abc import AsyncIterator, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from canned_anthropic import CannedAnthropic, Reply, canned_anthropic, message, rating
from canned_tool_use import tool_use
from planted_briefs import DRAFT
from planted_leads import Planted, Reader
from profile_requests import Someone, run
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from test_interview_routes import (
    Service,
    answer,
    interview_service,
    save_key,
    save_resume_text,
    signed_up,
    start,
)
from test_scoring_batch import SERVICE_KEY, WHOLE_PROFILE, add_person, add_posting
from with_anthropic import (
    anthropic_answerer,
    anthropic_brief_writer,
    anthropic_chooser,
    anthropic_interviewer,
    anthropic_model,
    anthropic_resume_tailor,
    check_with_anthropic,
)

from job_board.briefs.asking import take_brief
from job_board.briefs.runs import write_brief
from job_board.database import make_sessionmaker
from job_board.evaluation.people import PEOPLE
from job_board.interview.routes import interview_model_factory
from job_board.model_key.sealing import seal
from job_board.on_request.runs import RunServices
from job_board.questions import runs
from job_board.questions.asking import take_question
from job_board.scoring.batch import score_person
from job_board.tailoring.asking import take_resume
from job_board.tailoring.runs import write_resume

HELD = Path(__file__).with_name("what_anthropic_is_sent.json")
KEY = "an invented key"
# What tells one computer, or one run on it, from another.
THIS_COMPUTER = {
    "host",
    "user-agent",
    "x-stainless-arch",
    "x-stainless-os",
    "x-stainless-package-version",
    "x-stainless-runtime",
    "x-stainless-runtime-version",
}
PACE = {"leads_per_day": 10, "brief_from_score": None}


def shown(where: str, headers: Mapping[str, str], body: object) -> dict[str, Any]:
    kept = {name.lower(): value for name, value in headers.items()}
    return {
        "to": where,
        "headers": {
            name: "(this computer's)" if name in THIS_COMPUTER else kept[name]
            for name in sorted(kept)
        },
        "body": body,
    }


def received(server: CannedAnthropic) -> list[dict[str, Any]]:
    return [shown(f"POST {each.path}", each.headers, each.body) for each in server.received]


def held_to_the_file(use: str, sent: Iterable[dict[str, Any]]) -> None:
    held = json.loads(HELD.read_text()) if HELD.exists() else {}
    if os.environ.get("WRITE_WHAT_IS_SENT") == "1":
        held[use] = list(sent)
        HELD.write_text(json.dumps(dict(sorted(held.items())), indent=2) + "\n")
        return
    # As text, which holds the order of a body's fields where two dictionaries would not.
    assert json.dumps(list(sent), indent=2) == json.dumps(held[use], indent=2)


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    yield engine
    await engine.dispose()


async def test_the_scoring(engine: AsyncEngine) -> None:
    person = await add_person(engine, WHOLE_PROFILE, key=KEY)
    await add_posting(engine, workplace="remote", pay="$180,000 - $200,000", level="Senior")
    await add_posting(engine, title="Platform Lead", company=None, content=None)
    with canned_anthropic(rating(4, "A close match."), keeps_open=True) as server:
        result = await score_person(
            engine,
            make_sessionmaker(engine),
            person,
            service_key=SERVICE_KEY,
            model_factory=partial(anthropic_model, base_url=server.url),
        )
    assert (result.end, result.rated) == ("finished", 2)
    held_to_the_file("scoring", received(server))


async def interviewed(service: Service, who: Someone, *replies: Reply) -> CannedAnthropic:
    """The requests of an interview whose first question is answered once."""
    with canned_anthropic(*replies, keeps_open=True) as server:
        factory = partial(anthropic_interviewer, base_url=server.url)
        service.app.dependency_overrides[interview_model_factory] = lambda: factory
        assert (await start(service, who)).status_code == 202
        await service.settled()
        assert (await answer(service, who, "Ten leads a day.")).status_code == 202
        await service.settled()
    return server


async def test_the_interview(module_database_url: str) -> None:
    for who in signed_up(module_database_url):
        save_key(who, sealed=seal(KEY, who.person_id(), "anthropic", service_key=SERVICE_KEY))
        save_resume_text(who)
        async with interview_service(module_database_url) as service:
            server = await interviewed(
                service,
                who,
                message("How many leads a day?"),
                tool_use("save_pace", PACE),
                message("Saved. Where will you work?"),
            )
        assert len(server.received) == 3
        held_to_the_file("interview", received(server))


async def test_a_question_about_a_lead(
    module_database_url: str, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second request is made the last a question may make, which can call no tool."""
    monkeypatch.setattr(runs, "MODEL_CALLS", 2)
    run(module_database_url, "ALTER TABLE postings ALTER id RESTART WITH 4000")  # the id is sent
    sessions = make_sessionmaker(engine)
    planted = Planted(module_database_url)
    for who in signed_up(module_database_url):
        person = who.person_id()
        save_key(who, sealed=seal(KEY, person, "anthropic", service_key=SERVICE_KEY))
        lead = planted.posting(workplace="remote")
        planted.score(Reader(person, who.headers), lead, fit=70, gaps=["No Rust."])
        async with sessions() as session:
            asked = await take_question(session, person, "Does this one say what it pays?", lead)
        with canned_anthropic(
            tool_use("find_leads", {"company": "Example Co"}),
            message(f"No, [lead {lead}] does not."),
            keeps_open=True,
        ) as server:
            factory = partial(anthropic_answerer, base_url=server.url)
            await runs.answer_question(RunServices(sessions, SERVICE_KEY, factory), asked)
        assert len(server.received) == 2
        held_to_the_file("question", received(server))
    planted.remove()


async def test_a_brief_about_a_lead(module_database_url: str, engine: AsyncEngine) -> None:
    sessions = make_sessionmaker(engine)
    planted = Planted(module_database_url)
    for who in signed_up(module_database_url):
        person = who.person_id()
        save_key(who, sealed=seal(KEY, person, "anthropic", service_key=SERVICE_KEY))
        save_resume_text(who)
        profile = json.dumps(WHOLE_PROFILE)
        run(module_database_url, "INSERT INTO profiles VALUES (:p, :d)", p=person, d=profile)
        lead = planted.posting(workplace="remote")
        planted.score(Reader(person, who.headers), lead)
        async with sessions() as session:
            asked = await take_brief(session, person, lead)
        with canned_anthropic(message(json.dumps(DRAFT)), keeps_open=True) as server:
            writer = partial(anthropic_brief_writer, base_url=server.url)
            await write_brief(RunServices(sessions, SERVICE_KEY, writer), asked)
        assert len(server.received) == 1
        held_to_the_file("brief", received(server))
    planted.remove()


async def test_a_resume_tailored_for_a_lead(module_database_url: str, engine: AsyncEngine) -> None:
    sessions = make_sessionmaker(engine)
    planted = Planted(module_database_url)
    for who in signed_up(module_database_url):
        person = who.person_id()
        save_key(who, sealed=seal(KEY, person, "anthropic", service_key=SERVICE_KEY))
        save_resume_text(who)
        lead = planted.posting(workplace="remote")
        planted.score(Reader(person, who.headers), lead)
        async with sessions() as session:
            asked = await take_resume(session, person, lead)
        with canned_anthropic(message("{}"), keeps_open=True) as server:
            tailor = partial(anthropic_resume_tailor, base_url=server.url)
            await write_resume(RunServices(sessions, SERVICE_KEY, tailor), asked)
        assert len(server.received) == 1
        held_to_the_file("tailored resume", received(server))
    planted.remove()


async def test_the_evaluations_choice_of_an_answer() -> None:
    with canned_anthropic(message('{"topic": "pay"}'), keeps_open=True) as server:
        choose = anthropic_chooser(KEY, base_url=server.url)
        assert await choose("What would you take?", PEOPLE[0].answers) == "pay"
    held_to_the_file("evaluation's chooser", received(server))


async def test_the_check_of_a_key_tried_again_once() -> None:
    requests: list[httpx2.Request] = []

    async def overloaded(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(529, headers={"retry-after-ms": "1"})  # so the retry waits for none

    client = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(overloaded))
    assert await check_with_anthropic(KEY, http_client=client) == "unavailable"
    sent = [
        shown(f"{each.method} {each.url}", each.headers, each.read().decode()) for each in requests
    ]
    held_to_the_file("key check", sent)
