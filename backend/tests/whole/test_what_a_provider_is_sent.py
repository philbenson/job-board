"""Every request the service makes of a provider, whole, held to a file at the top of ``tests/``.

Each provider has a file of its own, ``what_<its code>_is_sent.json``.

Each use asks through the code the service runs, and its real client answers to
a local server or a fake transport. A request is held to the last character of
its body, the order of its fields included, since a prompt that has changed is
not read from the provider's cache; and to every header, but for the values that
name the computer, the run, or the versions of Python and of the client.

A change meant to alter what is sent rewrites its file, to be read in the diff:
``WRITE_WHAT_IS_SENT=1 uv run pytest -n 0 tests/whole/test_what_a_provider_is_sent.py``.
"""

import json
import os
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import openai
import pytest
from canned_anthropic import canned_anthropic, message
from canned_providers import EVERY, Canned
from canned_server import CannedServer, Reply, canned_server
from interview_service import (
    Service,
    answer,
    interview_service,
    save_key,
    save_resume_text,
    signed_up,
    start,
)
from planted_batches import SERVICE_KEY, WHOLE_PROFILE, add_person, add_posting
from planted_briefs import DRAFT
from planted_leads import Planted, Reader
from profile_requests import Someone
from repository_paths import TESTS
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from table_rows import run
from with_anthropic import anthropic_chooser

from job_board.briefs.asking import take_brief
from job_board.briefs.model import brief_model
from job_board.briefs.runs import write_brief
from job_board.database import make_sessionmaker
from job_board.evaluation.people.everyone import PEOPLE
from job_board.interview.model import interview_model
from job_board.interview.routes import interview_model_factory
from job_board.model_key.check import check_key
from job_board.model_key.sealing import seal
from job_board.model_runs.one_run import RunServices
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.google import GOOGLE
from job_board.providers.openai import OPENAI
from job_board.providers.provider import Provider
from job_board.questions import runs
from job_board.questions.asking import take_question
from job_board.questions.model import question_model
from job_board.scoring.batch import score_person
from job_board.scoring.model import rating_model
from job_board.table_codes import PURPOSES
from job_board.tailoring.asking import take_resume
from job_board.tailoring.model import tailoring_model
from job_board.tailoring.runs import write_resume

KEY = "an invented key"
# What the person keeps beside each posting that a model is asked about. Their own words go
# with a question alone, and what is private here goes nowhere.
OWN_WORDS = "The crew lead answers on Tuesdays"
NOTED = {
    "note": f"{OWN_WORDS}: https://private.example.com",
    "still_weighing": f"{OWN_WORDS}.",
    "own_fit": 4,
    "agency": f"{OWN_WORDS}, at www.private.example.com",
}
A_DOCUMENT = {"title": "PRIVATE", "about": "PRIVATE", "text": "PRIVATE"}
# The headers that name the computer, the run, or the versions of Python and of the client.
THIS_COMPUTER = {
    "host",
    "user-agent",
    "x-goog-api-client",
    "x-stainless-arch",
    "x-stainless-os",
    "x-stainless-package-version",
    "x-stainless-runtime",
    "x-stainless-runtime-version",
}
GAPS = {"apply_with": ["Kubernetes"], "trade_offs": []}

each_provider = pytest.mark.parametrize(
    "canned", EVERY, ids=[canned.provider.code for canned in EVERY]
)


def keeps_beside(planted: Planted, reader: Reader, posting: int) -> None:
    planted.note(reader, posting, **NOTED)
    planted.document(reader, posting, **A_DOCUMENT)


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


def received(server: CannedServer) -> list[dict[str, Any]]:
    return [shown(f"POST {each.path}", each.headers, each.body) for each in server.received]


def file_of(provider: str) -> Path:
    return TESTS / f"what_{provider}_is_sent.json"


def held_to_the_file(
    use: str, sent: Iterable[dict[str, Any]], *, provider: str = "anthropic"
) -> None:
    file = file_of(provider)
    held = json.loads(file.read_text()) if file.exists() else {}
    if os.environ.get("WRITE_WHAT_IS_SENT") == "1":
        held[use] = list(sent)
        file.write_text(json.dumps(dict(sorted(held.items())), indent=2) + "\n")
        return
    # As text, which holds the order of a body's fields where two dictionaries would not.
    assert json.dumps(list(sent), indent=2) == json.dumps(held[use], indent=2)


@each_provider
def test_a_request_is_held_for_each_use_of_a_key(canned: Canned) -> None:
    file = file_of(canned.provider.code)
    names = " ".join(json.loads(file.read_text()))
    # What is counted as "resumes" is held here as "tailored resume".
    words = [purpose.removesuffix("s").replace("_", " ") for purpose in PURPOSES]
    missing = [word for word in words if word not in names]
    assert not missing, (
        f"{file.name} holds no request named for {', '.join(missing)}. Write a test here that has "
        "the service ask for one, and hold it under a name with that word in it. Then write the "
        "files again, as this module's first lines say, and read what they gained"
    )


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    yield engine
    await engine.dispose()


@each_provider
async def test_the_scoring(module_database_url: str, engine: AsyncEngine, canned: Canned) -> None:
    provider = canned.provider
    # Or this person would be given the postings added for another provider too.
    run(module_database_url, "TRUNCATE postings CASCADE")
    person = await add_person(engine, WHOLE_PROFILE, key=KEY, provider=provider.code)
    planted = Planted(module_database_url)
    for posting in (
        await add_posting(engine, workplace="remote", pay="$180,000 - $200,000", level="Senior"),
        await add_posting(engine, title="Platform Lead", company=None, content=None),
    ):
        keeps_beside(planted, Reader(person, {}), posting)
    planted.remove()  # its connection: the postings and the person are not its own
    rated = canned.said('{"score": 4, "reason": "A close match."}')
    with canned_server(rated, keeps_open=True) as server:
        result = await score_person(
            engine,
            make_sessionmaker(engine),
            person,
            service_key=SERVICE_KEY,
            model_factory=partial(rating_model, provider, base_url=server.url),
        )
    assert (result.end, result.rated) == ("finished", 2)
    held_to_the_file("scoring", received(server), provider=provider.code)


async def interviewed(
    service: Service, who: Someone, provider: Provider, *replies: Reply
) -> CannedServer:
    """The requests of an interview whose first question is answered once."""
    with canned_server(*replies) as server:
        factory = partial(interview_model, provider, base_url=server.url)
        service.app.dependency_overrides[interview_model_factory] = lambda: factory
        assert (await start(service, who)).status_code == 202
        await service.settled()
        assert (await answer(service, who, "Without Kubernetes.")).status_code == 202
        await service.settled()
    return server


@each_provider
async def test_the_interview(module_database_url: str, canned: Canned) -> None:
    provider = canned.provider
    for who in signed_up(module_database_url):
        sealed = seal(KEY, who.person_id(), provider.code, service_key=SERVICE_KEY)
        save_key(who, sealed=sealed, provider=provider.code)
        save_resume_text(who)
        async with interview_service(module_database_url) as service:
            server = await interviewed(
                service,
                who,
                provider,
                canned.said("What would you apply without?"),
                canned.calling("save_gaps", GAPS),
                canned.said("Saved. Where will you work?"),
            )
        assert len(server.received) == 3
        held_to_the_file("interview", received(server), provider=provider.code)


@each_provider
async def test_a_question_about_a_lead(
    module_database_url: str, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, canned: Canned
) -> None:
    """The second request is made the last a question may make, which can call no tool."""
    monkeypatch.setattr(runs, "MODEL_CALLS", 2)
    monkeypatch.setattr(runs, "today_in_utc", lambda: date(2026, 3, 1))
    # The id is sent, so it is the same one for each provider.
    run(module_database_url, "TRUNCATE postings CASCADE")
    run(module_database_url, "ALTER TABLE postings ALTER id RESTART WITH 4000")
    provider = canned.provider
    sessions = make_sessionmaker(engine)
    planted = Planted(module_database_url)
    for who in signed_up(module_database_url):
        person = who.person_id()
        sealed = seal(KEY, person, provider.code, service_key=SERVICE_KEY)
        save_key(who, sealed=sealed, provider=provider.code)
        lead = planted.posting(workplace="remote")
        planted.score(Reader(person, who.headers), lead, fit=70, gaps=["No Rust."])
        keeps_beside(planted, Reader(person, who.headers), lead)
        async with sessions() as session:
            asked = await take_question(session, person, "Does this one say what it pays?", lead)
        with canned_server(
            canned.calling("find_leads", {"company": "Example Co"}),
            canned.said(f"No, [lead {lead}] does not."),
        ) as server:
            factory = partial(question_model, provider, base_url=server.url)
            await runs.answer_question(RunServices(sessions, SERVICE_KEY, factory), asked)
        assert len(server.received) == 2
        held_to_the_file("question", received(server), provider=provider.code)
    planted.remove()


@each_provider
async def test_a_brief_about_a_lead(
    module_database_url: str, engine: AsyncEngine, canned: Canned
) -> None:
    provider = canned.provider
    sessions = make_sessionmaker(engine)
    planted = Planted(module_database_url)
    for who in signed_up(module_database_url):
        person = who.person_id()
        sealed = seal(KEY, person, provider.code, service_key=SERVICE_KEY)
        save_key(who, sealed=sealed, provider=provider.code)
        save_resume_text(who)
        profile = json.dumps(WHOLE_PROFILE)
        run(module_database_url, "INSERT INTO profiles VALUES (:p, :d)", p=person, d=profile)
        lead = planted.posting(workplace="remote")
        planted.score(Reader(person, who.headers), lead)
        keeps_beside(planted, Reader(person, who.headers), lead)
        async with sessions() as session:
            asked = await take_brief(session, person, lead)
        with canned_server(canned.said(json.dumps(DRAFT))) as server:
            factory = partial(brief_model, provider, base_url=server.url)
            await write_brief(RunServices(sessions, SERVICE_KEY, factory), asked)
        assert len(server.received) == 1
        held_to_the_file("brief", received(server), provider=provider.code)
    planted.remove()


@each_provider
async def test_a_resume_tailored_for_a_lead(
    module_database_url: str, engine: AsyncEngine, canned: Canned
) -> None:
    provider = canned.provider
    sessions = make_sessionmaker(engine)
    planted = Planted(module_database_url)
    for who in signed_up(module_database_url):
        person = who.person_id()
        sealed = seal(KEY, person, provider.code, service_key=SERVICE_KEY)
        save_key(who, sealed=sealed, provider=provider.code)
        save_resume_text(who)
        lead = planted.posting(workplace="remote")
        planted.score(Reader(person, who.headers), lead)
        keeps_beside(planted, Reader(person, who.headers), lead)
        async with sessions() as session:
            asked = await take_resume(session, person, lead)
        with canned_server(canned.said("{}")) as server:
            factory = partial(tailoring_model, provider, base_url=server.url)
            await write_resume(RunServices(sessions, SERVICE_KEY, factory), asked)
        assert len(server.received) == 1
        held_to_the_file("tailored resume", received(server), provider=provider.code)
    planted.remove()


@each_provider
def test_a_note_goes_with_a_question_alone_and_an_address_or_a_document_with_nothing(
    canned: Canned,
) -> None:
    sent = json.loads(file_of(canned.provider.code).read_text())
    assert {use for use, requests in sent.items() if OWN_WORDS in json.dumps(requests)} == {
        "question"
    }
    assert "private" not in json.dumps(sent).lower()


async def test_the_evaluations_choice_of_an_answer() -> None:
    with canned_anthropic(message('{"topic": "pay"}')) as server:
        async with anthropic_chooser(KEY, base_url=server.url) as choose:
            assert await choose("What would you take?", PEOPLE[0].answers) == "pay"
    held_to_the_file("evaluation's chooser", received(server))


@pytest.mark.parametrize(
    ("provider", "client"),
    [
        (ANTHROPIC, anthropic.DefaultAsyncHttpxClient),
        (OPENAI, openai.DefaultAsyncHttpxClient),
        (GOOGLE, httpx2.AsyncClient),
    ],
    ids=["anthropic", "openai", "google"],
)
async def test_the_check_of_a_key_as_often_as_it_is_tried(
    provider: Provider, client: Callable[..., httpx2.AsyncClient]
) -> None:
    requests: list[httpx2.Request] = []

    async def overloaded(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(529, headers={"retry-after-ms": "1"})  # so the retry waits for none

    answering = client(transport=httpx2.MockTransport(overloaded))
    assert await check_key(provider, KEY, http_client=answering) == "unavailable"
    sent = [
        shown(f"{each.method} {each.url}", each.headers, each.read().decode()) for each in requests
    ]
    held_to_the_file("key check", sent, provider=provider.code)
