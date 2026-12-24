"""Each provider's real model tailoring a resume, against a canned server, through a whole run."""

import json
import secrets
from collections.abc import Callable
from functools import partial
from typing import Any

import anthropic
import pytest
from canned_providers import EVERY, Canned
from canned_server import Reply, canned_server
from langchain_anthropic import ChatAnthropic
from planted_briefs import lead, person_ready
from planted_leads import Planted
from planted_questions import KEY, SERVICE_KEY
from planted_resumes import AS_TEXT, DRAFT
from with_anthropic import anthropic_resume_tailor

from job_board.database import make_engine, make_sessionmaker
from job_board.on_request.runs import RunServices
from job_board.providers.anthropic import ANTHROPIC, ANTHROPIC_API
from job_board.tailoring.asking import ResumeOfJob, resume_of, take_resume
from job_board.tailoring.model import reply_seconds, tailoring_model
from job_board.tailoring.runs import write_resume


@pytest.mark.parametrize("canned", EVERY, ids=lambda canned: canned.provider.code)
@pytest.mark.parametrize(
    ("answered", "text", "failure"),
    [
        (lambda canned: canned.said(json.dumps(DRAFT)), AS_TEXT, None),
        # A client that mends what was cut off makes a resume of this.
        (
            lambda canned: canned.cut_off('{"contact": [1], "sections": [{"heading"'),
            None,
            "cut-off",
        ),
        (lambda canned: canned.declined(), None, "declined"),
        (lambda canned: canned.said("I would rather talk."), None, "empty-reply"),
    ],
    ids=["a resume", "cut off", "declined", "in prose"],
)
async def test_a_whole_run_asks_once_on_the_persons_key_and_reads_how_the_reply_ended(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    canned: Canned,
    answered: Callable[[Canned], Reply],
    text: str | None,
    failure: str | None,
) -> None:
    # Either variable would otherwise send a key of Anthropic's to whatever it names.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_URL", "http://127.0.0.1:9")
    planted = Planted(migrated_database_url)
    engine = make_engine(migrated_database_url)
    sessions = make_sessionmaker(engine)
    shown: ResumeOfJob | None
    try:
        reader = person_ready(planted, provider=canned.provider.code)
        job = lead(planted, reader)
        with canned_server(answered(canned)) as server:
            tailor = partial(tailoring_model, canned.provider, base_url=server.url)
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
    assert sum(KEY in value for value in request.headers.values()) == 1
    assert KEY not in request.path + json.dumps(request.body)


async def test_the_model_gives_up_in_its_own_time_goes_to_anthropic_and_hides_the_key() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    async with anthropic_resume_tailor(key) as model:
        assert isinstance(model, ChatAnthropic)
        clients: list[Any] = [model._async_client, model._client]
        assert [str(client.base_url) for client in clients] == [ANTHROPIC_API] * 2
        expected = anthropic.Timeout(reply_seconds(ANTHROPIC), connect=5.0)
        assert [client.timeout for client in clients] == [expected, expected]
        assert [client.max_retries for client in clients] == [0, 0]
        assert key not in repr(model)
