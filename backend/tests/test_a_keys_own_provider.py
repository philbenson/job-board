"""A key is opened, used, counted and marked as its own row's provider says.

The table lets in one provider's keys alone, which would hide a place that takes
every key for Anthropic's. Its check is taken away here, in this module's own
database, and a person's key is of a provider made up for these tests, whose
model is a scripted one.
"""

import base64
import json
import secrets
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from typing import Any, cast

import httpx
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from profile_requests import Someone, run
from pydantic import BaseModel
from scripted_model import scripted
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY, make_settings
from usage_rows import METADATA, counted_for

from job_board.app import create_app
from job_board.briefs.draft import Draft
from job_board.database import make_engine, make_sessionmaker
from job_board.interview.answers import readiness
from job_board.model_key.check import CheckOutcome, get_key_checker
from job_board.model_key.failure import KeyFailure
from job_board.model_key.sealing import seal
from job_board.model_runs import ModelRuns
from job_board.providers import anthropic
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.named import PROVIDERS
from job_board.providers.provider import ChatLimits, ProviderCode, TokenCounts
from job_board.scoring.batch import BatchResult, score_person
from job_board.scoring.model import Rating
from job_board.scoring.people import candidate, eligible_people

SERVICE_KEY = base64.urlsafe_b64decode(MODEL_KEY_ENCRYPTION_KEY)
CODE = "other"
MODEL = "other-model-1"
KEY = "the key a person made with the other provider"
# How the made-up provider reads any reply, unlike what Anthropic's module makes of it.
AS_COUNTED = TokenCounts(input=1, cache_read=2, cache_write=3, output=4)
ONE_CALL = (1, 1, 2, 3, 4)  # the call, then each kind


class OtherRefused(Exception):
    """What the made-up provider's client raises for a key it does not take."""


def refused(_: Exception) -> tuple[str, KeyFailure | None]:
    return "rejected", "rejected"


@dataclass
class Other:
    """What the made-up provider was handed, and what its model answers."""

    keys: list[str] = field(default_factory=list)
    replies: list[AIMessage | BaseException] = field(default_factory=list)
    loaded_in: list[threading.Thread] = field(default_factory=list)

    def load_client(self) -> None:
        self.loaded_in.append(threading.current_thread())

    def chat_model(self, key: str, limits: ChatLimits, base_url: str | None) -> BaseChatModel:
        self.keys.append(key)
        model = scripted()
        model.script.extend(self.replies)
        return model


@pytest.fixture
def other(monkeypatch: pytest.MonkeyPatch, closed_port: int) -> Other:
    # A place that took this key for Anthropic's would send it there.
    monkeypatch.setattr(anthropic, "ANTHROPIC_API", f"http://127.0.0.1:{closed_port}")
    made = Other()
    provider = replace(
        ANTHROPIC,
        code=cast(ProviderCode, CODE),
        name="The other provider",
        model=MODEL,
        load_client=made.load_client,
        chat_model=made.chat_model,
        answering=lambda chat, form: chat | RunnableLambda(read_as(form)),
        token_counts=lambda _: AS_COUNTED,
        errors=lambda: (OtherRefused,),
        failure_reason=refused,
    )
    monkeypatch.setitem(PROVIDERS, CODE, provider)
    return made


def read_as(form: type[BaseModel] | dict[str, Any]) -> Callable[[AIMessage], dict[str, object]]:
    assert isinstance(form, type)

    def read(reply: AIMessage) -> dict[str, object]:
        return {"raw": reply, "parsed": form.model_validate_json(reply.text), "parsing_error": None}

    return read


@pytest.fixture(scope="module")
def database_url(module_database_url: str) -> str:
    run(
        module_database_url,
        "ALTER TABLE model_keys DROP CONSTRAINT ck_model_keys_provider_is_known",
    )
    return module_database_url


@pytest.fixture
def someone(database_url: str) -> Iterator[Someone]:
    """Someone with a title, a posting to rate, a checked resume and a key of the other provider."""
    run(database_url, "TRUNCATE postings CASCADE")
    who = Someone(database_url)
    run(database_url, "INSERT INTO people (clerk_user_id) VALUES (:user)", user=who.clerk_user_id)
    person = who.person_id()
    run(
        database_url,
        "INSERT INTO profiles (person_id, document) VALUES (:person, :document)",
        person=person,
        document=json.dumps({"target_titles": ["Staff Engineer"]}),
    )
    run(
        database_url,
        "INSERT INTO resumes (person_id, object_key, size_bytes, text_state, text, text_checked_at)"
        " VALUES (:person, :key, 9, 'found', 'Ran a platform.', now())",
        person=person,
        key=f"resumes/{secrets.token_hex(8)}.pdf",
    )
    run(
        database_url,
        "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at) "
        "VALUES (:person, :code, :sealed, :last_four, now())",
        person=person,
        code=CODE,
        sealed=seal(KEY, person, CODE, service_key=SERVICE_KEY),
        last_four=KEY[-4:],
    )
    run(
        database_url,
        "INSERT INTO postings (source, board, external_id, title, company_name, url, "
        "content_html, source_updated_at, first_seen_at, last_seen_at) VALUES ('greenhouse', "
        "'example', '1', 'Staff Engineer', 'Example Co', 'https://boards.example.com/1', "
        "'<p>Build the platform.</p>', now(), now(), now())",
    )
    yield who
    who.remove()


def key_failure(who: Someone) -> str | None:
    (row,) = run(
        who.database_url,
        "SELECT failure FROM model_keys WHERE person_id = :person",
        person=who.person_id(),
    )
    failure: str | None = row.failure
    return failure


async def scored(who: Someone) -> BatchResult:
    engine = make_engine(who.database_url)
    try:
        return await score_person(
            engine,
            make_sessionmaker(engine),
            who.person_id(),
            service_key=SERVICE_KEY,
            model_factory=None,
        )
    finally:
        await engine.dispose()


@asynccontextmanager
async def a_service(
    database_url: str, *, checked: CheckOutcome = "unavailable"
) -> AsyncIterator[tuple[httpx.AsyncClient, ModelRuns]]:
    """The service, where checking a key to be saved comes to ``checked`` and asks nobody."""

    async def check(key: str) -> CheckOutcome:
        return checked

    app = create_app(make_settings(database_url=database_url))
    app.dependency_overrides[get_key_checker] = lambda: check
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, app.state.model_runs


async def interviewed(who: Someone) -> dict[str, object]:
    """The interview as its page reads it, once the run its start began has ended."""
    async with a_service(who.database_url) as (client, runs):
        assert (await client.post("/interview", headers=who.headers)).status_code == 202
        await runs.settle()
        interview: dict[str, object] = (await client.get("/interview", headers=who.headers)).json()
        return interview


async def questioned(who: Someone) -> dict[str, object]:
    """A question about their leads as its page reads it, once its run has ended."""
    async with a_service(who.database_url) as (client, runs):
        body = {"question": "Which of my leads are remote?"}
        asked = await client.post("/questions", json=body, headers=who.headers)
        assert asked.status_code == 202
        await runs.settle()
        read = (await client.get("/questions/latest", headers=who.headers)).json()
        last: dict[str, object] = read["last"]
        return last


async def written(who: Someone, kind: str) -> dict[str, object]:
    """What there is of a brief about their one lead, or a resume for it, once its run ended."""
    (row,) = run(
        who.database_url,
        "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model, scored_at) "
        "SELECT :person, id, 'scored', 4, 'A close match.', 'a-model', now() FROM postings "
        "RETURNING posting_id",
        person=who.person_id(),
    )
    path = f"/leads/{row.posting_id}/{kind}"
    async with a_service(who.database_url) as (client, runs):
        assert (await client.post(path, headers=who.headers)).status_code == 202
        await runs.settle()
        found: dict[str, object] = (await client.get(path, headers=who.headers)).json()
        return found


async def test_a_rating_is_asked_for_kept_and_counted_as_the_keys_own_providers(
    other: Other, someone: Someone
) -> None:
    rating = Rating(score=4, reason="A close match.")
    other.replies.append(AIMessage(rating.model_dump_json(), usage_metadata=METADATA))

    result = await scored(someone)

    assert (result.rated, result.reason, other.keys) == (1, None, [KEY])
    assert [
        row.model
        for row in run(
            someone.database_url,
            "SELECT model FROM scores WHERE person_id = :person",
            person=someone.person_id(),
        )
    ] == [MODEL]
    assert counted_for(someone.database_url, someone.person_id()) == {("scoring", MODEL): ONE_CALL}


async def test_a_key_its_own_provider_refuses_a_rating_is_marked(
    other: Other, someone: Someone
) -> None:
    other.replies.append(OtherRefused())

    result = await scored(someone)

    assert (result.end, result.reason) == ("stopped", "rejected")
    assert key_failure(someone) == "rejected"


async def test_an_interview_is_held_with_the_keys_own_provider(
    other: Other, someone: Someone
) -> None:
    other.replies.append(AIMessage("Which work would you like?", usage_metadata=METADATA))

    interview = await interviewed(someone)

    assert (interview["status"], other.keys) == ("waiting", [KEY])
    # The event loop answers everybody else's requests while a client loads.
    assert len(other.loaded_in) == 1
    assert other.loaded_in[0] is not threading.current_thread()
    assert counted_for(someone.database_url, someone.person_id()) == {
        ("interview", MODEL): ONE_CALL
    }


async def test_a_key_its_own_provider_refuses_an_interview_is_marked(
    other: Other, someone: Someone
) -> None:
    other.replies.append(OtherRefused())

    interview = await interviewed(someone)

    assert (interview["status"], interview["failure"]) == ("failed", "rejected")
    assert key_failure(someone) == "rejected"


async def test_a_question_is_answered_by_the_keys_own_provider(
    other: Other, someone: Someone
) -> None:
    other.replies.append(AIMessage("None of them is.", usage_metadata=METADATA))

    last = await questioned(someone)

    assert (last["answer"], other.keys) == ([{"text": "None of them is."}], [KEY])
    # As for an interview: the event loop answers everybody else meanwhile.
    assert len(other.loaded_in) == 1
    assert other.loaded_in[0] is not threading.current_thread()
    assert counted_for(someone.database_url, someone.person_id()) == {
        ("questions", MODEL): ONE_CALL
    }


async def test_a_key_its_own_provider_refuses_a_question_is_marked(
    other: Other, someone: Someone
) -> None:
    other.replies.append(OtherRefused())

    assert (await questioned(someone))["failure"] == "rejected"
    assert key_failure(someone) == "rejected"


async def test_a_brief_is_written_by_the_keys_own_provider(other: Other, someone: Someone) -> None:
    draft = Draft(job=["You would build it."], fits=[], gaps=[], questions=[], not_said=[])
    other.replies.append(AIMessage(draft.model_dump_json(), usage_metadata=METADATA))

    found = await written(someone, "brief")

    assert found["brief"] is not None
    assert (found["failure"], other.keys) == (None, [KEY])
    assert len(other.loaded_in) == 1
    assert other.loaded_in[0] is not threading.current_thread()
    assert counted_for(someone.database_url, someone.person_id()) == {("briefs", MODEL): ONE_CALL}


async def test_a_resume_is_tailored_by_the_keys_own_provider(
    other: Other, someone: Someone
) -> None:
    line = {"text": "Six years of Go", "rests_on": [1]}
    draft = {"contact": [], "sections": [{"heading": "Skills", "lines": [line]}]}
    other.replies.append(AIMessage(json.dumps(draft), usage_metadata=METADATA))

    found = await written(someone, "resume")

    assert found["resume"] is not None
    assert (found["failure"], other.keys) == (None, [KEY])
    assert other.loaded_in[0] is not threading.current_thread()
    assert counted_for(someone.database_url, someone.person_id()) == {("resumes", MODEL): ONE_CALL}


@pytest.mark.parametrize("kind", ["brief", "resume"])
async def test_a_key_its_own_provider_refuses_a_brief_or_a_resume_is_marked(
    other: Other, someone: Someone, kind: str
) -> None:
    other.replies.append(OtherRefused())

    assert (await written(someone, kind))["failure"] == "rejected"
    assert key_failure(someone) == "rejected"


async def test_a_key_of_a_provider_this_build_does_not_know_is_no_key(someone: Someone) -> None:
    person = someone.person_id()
    engine = make_engine(someone.database_url)
    async with make_sessionmaker(engine)() as session:
        assert await eligible_people(session) == []
        assert await candidate(session, person) is None
        assert (await readiness(session, person)).missing == ["working-key"]
    await engine.dispose()
    async with a_service(someone.database_url) as (client, _):
        assert (await client.get("/model-key", headers=someone.headers)).status_code == 404


def keys_of(who: Someone) -> list[tuple[str, str]]:
    return [
        (row.provider, row.last_four)
        for row in run(
            who.database_url,
            "SELECT provider, last_four FROM model_keys WHERE person_id = :person",
            person=who.person_id(),
        )
    ]


async def save_anthropics_key(who: Someone, *, checked: CheckOutcome) -> int:
    async with a_service(who.database_url, checked=checked) as (client, _):
        body = {"provider": ANTHROPIC.code, "key": "a-key-made-with-anthropic-1234"}
        return (await client.put("/model-key", json=body, headers=who.headers)).status_code


async def test_removing_the_key_takes_one_of_a_provider_this_build_does_not_know(
    someone: Someone,
) -> None:
    async with a_service(someone.database_url) as (client, _):
        assert (await client.delete("/model-key", headers=someone.headers)).status_code == 204
    assert keys_of(someone) == []


async def test_a_saved_key_takes_the_place_of_one_of_another_provider(someone: Someone) -> None:
    """In a table that lets a person have one row, so the old key has to go before the new comes."""
    run(
        someone.database_url,
        "ALTER TABLE model_keys ADD CONSTRAINT one_row_a_person UNIQUE (person_id)",
    )
    try:
        assert await save_anthropics_key(someone, checked="accepted") == 200
    finally:
        run(someone.database_url, "ALTER TABLE model_keys DROP CONSTRAINT one_row_a_person")
    assert keys_of(someone) == [(ANTHROPIC.code, "1234")]


async def test_a_key_the_check_refuses_leaves_one_of_another_provider_in_place(
    someone: Someone,
) -> None:
    assert await save_anthropics_key(someone, checked="rejected") == 422
    assert keys_of(someone) == [(CODE, KEY[-4:])]
