"""The real model that tailors a resume, against a canned local server, through a whole run."""

import json
import secrets
from functools import partial
from typing import Any

import anthropic
import pytest
from canned_anthropic import Reply, canned_anthropic, message
from langchain_anthropic import ChatAnthropic
from planted_briefs import lead, person_ready
from planted_leads import Planted
from planted_questions import KEY, SERVICE_KEY
from planted_resumes import AS_TEXT, DRAFT
from with_anthropic import anthropic_resume_tailor

from job_board.database import make_engine, make_sessionmaker
from job_board.on_request.runs import RunServices
from job_board.providers.anthropic import ANTHROPIC_API
from job_board.tailoring.asking import ResumeOfJob, resume_of, take_resume
from job_board.tailoring.model import REPLY_SECONDS
from job_board.tailoring.runs import write_resume


def cut_off() -> Reply:
    reply = message('{"contact": [1], "sections": [{"heading": "Exp')
    reply.body["stop_reason"] = "max_tokens"
    return reply


@pytest.mark.parametrize(
    ("reply", "text", "failure"),
    [(message(json.dumps(DRAFT)), AS_TEXT, None), (cut_off(), None, "cut-off")],
)
async def test_a_whole_run_asks_once_on_the_persons_key_and_reads_how_the_reply_ended(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    reply: Reply,
    text: str | None,
    failure: str | None,
) -> None:
    # Either variable would otherwise send the person's key to whatever it names.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_URL", "http://127.0.0.1:9")
    planted = Planted(migrated_database_url)
    engine = make_engine(migrated_database_url)
    sessions = make_sessionmaker(engine)
    shown: ResumeOfJob | None
    try:
        reader = person_ready(planted)
        job = lead(planted, reader)
        with canned_anthropic(reply) as server:
            tailor = partial(anthropic_resume_tailor, base_url=server.url)
            async with sessions() as session:
                asked = await take_resume(session, reader.id, job)
            await write_resume(RunServices(sessions, SERVICE_KEY, tailor), asked)
            async with sessions() as session:
                shown = await resume_of(session, reader.id, job)
    finally:
        planted.remove()
        await engine.dispose()

    assert shown is not None
    assert (None if shown.resume is None else shown.resume.text, shown.failure) == (text, failure)
    [request] = server.received
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in json.dumps(request.body)


def test_the_model_gives_up_on_a_reply_in_its_time_goes_to_anthropic_and_hides_the_key() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    model = anthropic_resume_tailor(key)
    assert isinstance(model, ChatAnthropic)
    clients: list[Any] = [model._async_client, model._client]
    assert [str(client.base_url) for client in clients] == [ANTHROPIC_API] * 2
    expected = anthropic.Timeout(REPLY_SECONDS, connect=5.0)
    assert [client.timeout for client in clients] == [expected, expected]
    assert [client.max_retries for client in clients] == [0, 0]
    assert key not in repr(model)
