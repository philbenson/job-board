"""The real model that writes a brief, against a canned local server, through a whole run."""

import json
import secrets
from functools import partial
from typing import Any

import anthropic
import pytest
from canned_anthropic import Reply, canned_anthropic, message
from langchain_anthropic import ChatAnthropic
from planted_briefs import DRAFT, lead, person_ready
from planted_leads import Planted
from planted_questions import KEY, SERVICE_KEY
from with_anthropic import anthropic_brief_writer

from job_board.briefs.asking import BriefOfJob, brief_of, take_brief
from job_board.briefs.model import REPLY_SECONDS
from job_board.briefs.runs import write_brief
from job_board.database import make_engine, make_sessionmaker
from job_board.on_request.runs import RunServices
from job_board.providers.anthropic import ANTHROPIC_API


def ended_by(reason: str, text: str = '{"job": ["You would') -> Reply:
    reply = message(text)
    reply.body["stop_reason"] = reason
    return reply


@pytest.mark.parametrize(
    ("reply", "first_line", "failure"),
    [
        (message(json.dumps(DRAFT)), "You would build the platform.", None),
        (ended_by("max_tokens"), None, "cut-off"),
        (ended_by("refusal"), None, "declined"),
        (message("I would rather talk."), None, "empty-reply"),
    ],
)
async def test_a_whole_run_asks_once_on_the_persons_key_and_reads_how_the_reply_ended(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    reply: Reply,
    first_line: str | None,
    failure: str | None,
) -> None:
    # Either variable would otherwise send the person's key to whatever it names.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_URL", "http://127.0.0.1:9")
    planted = Planted(migrated_database_url)
    engine = make_engine(migrated_database_url)
    sessions = make_sessionmaker(engine)
    shown: BriefOfJob | None
    try:
        reader = person_ready(planted)
        job = lead(planted, reader)
        with canned_anthropic(reply) as server:
            writer = partial(anthropic_brief_writer, base_url=server.url)
            async with sessions() as session:
                asked = await take_brief(session, reader.id, job)
            await write_brief(RunServices(sessions, SERVICE_KEY, writer), asked)
            async with sessions() as session:
                shown = await brief_of(session, reader.id, job)
    finally:
        planted.remove()
        await engine.dispose()

    assert shown is not None
    assert shown.failure == failure
    assert (None if shown.brief is None else shown.brief.job[0]) == first_line
    [request] = server.received
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert "x-api-key" not in request.headers
    assert KEY not in json.dumps(request.body)


def test_the_model_gives_up_on_a_reply_in_its_time_goes_to_anthropic_and_hides_the_key() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    model = anthropic_brief_writer(key)
    assert isinstance(model, ChatAnthropic)
    clients: list[Any] = [model._async_client, model._client]
    assert [str(client.base_url) for client in clients] == [ANTHROPIC_API] * 2
    expected = anthropic.Timeout(REPLY_SECONDS, connect=5.0)
    assert [client.timeout for client in clients] == [expected, expected]
    assert [client.max_retries for client in clients] == [0, 0]
    assert key not in repr(model)
