"""The real model that answers a question, against a canned local server, through a whole run."""

import json
import secrets
from functools import partial
from typing import Any

import anthropic
import pytest
from canned_anthropic import canned_anthropic, message
from canned_tool_use import tool_use
from langchain_anthropic import ChatAnthropic
from planted_leads import Planted
from planted_questions import KEY, SERVICE_KEY, save_key

from job_board.database import make_engine, make_sessionmaker
from job_board.model_key.check import ANTHROPIC_API, CHECK_MODEL
from job_board.questions.asking import questions_of, take_question
from job_board.questions.limits import MODEL_CALLS
from job_board.questions.model import REPLY_SECONDS, anthropic_answerer
from job_board.questions.prompt import ANSWER_NOW, INSTRUCTIONS
from job_board.questions.runs import QuestionServices, answer_question
from job_board.questions.tools import TOOLS


async def test_a_whole_run_sends_the_tools_the_cached_instructions_and_a_last_call_without_a_tool(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Either variable would otherwise send the person's key to whatever it names.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_URL", "http://127.0.0.1:9")
    planted = Planted(migrated_database_url)
    engine = make_engine(migrated_database_url)
    sessions = make_sessionmaker(engine)
    try:
        reader = planted.person()
        save_key(planted, reader)
        looks = [tool_use("find_leads", {"pay_at_least": 70_000})] * (MODEL_CALLS - 1)
        with canned_anthropic(*looks, message("None of them.")) as server:
            answerer = partial(anthropic_answerer, base_url=server.url)
            async with sessions() as session:
                asked = await take_question(session, reader.id, "Which pay over $70,000?", None)
            await answer_question(QuestionServices(sessions, SERVICE_KEY, answerer), asked)
            async with sessions() as session:
                last = (await questions_of(session, reader.id)).last
    finally:
        planted.remove()
        await engine.dispose()

    assert last is not None
    assert [part.model_dump() for part in last.answer or []] == [{"text": "None of them."}]
    assert len(server.received) == MODEL_CALLS
    for request in server.received:
        assert request.path == "/v1/messages"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert "x-api-key" not in request.headers
        assert KEY not in json.dumps(request.body)
        assert request.body["model"] == CHECK_MODEL
        assert request.body["max_tokens"] == 3000
        assert request.body["thinking"] == {"type": "adaptive", "display": "omitted"}
        assert request.body["output_config"] == {"effort": "low"}
        assert request.body["tools"] == list(TOOLS)
        [system] = request.body["system"]
        assert system["text"] == INSTRUCTIONS
        assert system["cache_control"] == {"type": "ephemeral"}
    *earlier, final = [request.body for request in server.received]
    assert all("tool_choice" not in body for body in earlier)
    assert [body["cache_control"] for body in earlier] == [{"type": "ephemeral"}] * len(earlier)
    assert final["tool_choice"] == {"type": "none"}
    assert "cache_control" not in final
    assert ANSWER_NOW in json.dumps(final["messages"][-1])


def test_the_model_gives_up_on_a_reply_in_its_time_goes_to_anthropic_and_hides_the_key() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    model = anthropic_answerer(key)
    assert isinstance(model, ChatAnthropic)
    clients: list[Any] = [model._async_client, model._client]
    assert [str(client.base_url) for client in clients] == [ANTHROPIC_API] * 2
    expected = anthropic.Timeout(REPLY_SECONDS, connect=5.0)
    assert [client.timeout for client in clients] == [expected, expected]
    assert [client.max_retries for client in clients] == [0, 0]
    assert key not in repr(model)
