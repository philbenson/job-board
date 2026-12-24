"""Each provider's real model writing a brief, against a canned server, through a whole run."""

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
from planted_briefs import DRAFT, lead, person_ready
from planted_leads import Planted
from planted_questions import KEY, SERVICE_KEY
from with_anthropic import anthropic_brief_writer

from job_board.briefs.asking import BriefOfJob, brief_of, take_brief
from job_board.briefs.model import brief_model, reply_seconds
from job_board.briefs.runs import write_brief
from job_board.database import make_engine, make_sessionmaker
from job_board.on_request.runs import RunServices
from job_board.providers.anthropic import ANTHROPIC, ANTHROPIC_API


@pytest.mark.parametrize("canned", EVERY, ids=lambda canned: canned.provider.code)
@pytest.mark.parametrize(
    ("answered", "first_line", "failure"),
    [
        (lambda canned: canned.said(json.dumps(DRAFT)), "You would build the platform.", None),
        # A client that mends what was cut off makes a brief of this.
        (lambda canned: canned.cut_off('{"job": ["You would build'), None, "cut-off"),
        (lambda canned: canned.declined(), None, "declined"),
        (lambda canned: canned.said("I would rather talk."), None, "empty-reply"),
    ],
    ids=["a brief", "cut off", "declined", "in prose"],
)
async def test_a_whole_run_asks_once_on_the_persons_key_and_reads_how_the_reply_ended(
    migrated_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    canned: Canned,
    answered: Callable[[Canned], Reply],
    first_line: str | None,
    failure: str | None,
) -> None:
    # Either variable would otherwise send a key of Anthropic's to whatever it names.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_URL", "http://127.0.0.1:9")
    planted = Planted(migrated_database_url)
    engine = make_engine(migrated_database_url)
    sessions = make_sessionmaker(engine)
    shown: BriefOfJob | None
    try:
        reader = person_ready(planted, provider=canned.provider.code)
        job = lead(planted, reader)
        with canned_server(answered(canned)) as server:
            writer = partial(brief_model, canned.provider, base_url=server.url)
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
    assert sum(KEY in value for value in request.headers.values()) == 1
    assert KEY not in request.path + json.dumps(request.body)


async def test_the_model_gives_up_in_its_own_time_goes_to_anthropic_and_hides_the_key() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    async with anthropic_brief_writer(key) as model:
        assert isinstance(model, ChatAnthropic)
        clients: list[Any] = [model._async_client, model._client]
        assert [str(client.base_url) for client in clients] == [ANTHROPIC_API] * 2
        expected = anthropic.Timeout(reply_seconds(ANTHROPIC), connect=5.0)
        assert [client.timeout for client in clients] == [expected, expected]
        assert [client.max_retries for client in clients] == [0, 0]
        assert key not in repr(model)
