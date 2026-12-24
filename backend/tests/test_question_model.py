"""The real model that answers a question, against a canned local server, through a whole run."""

import json
import secrets
from functools import partial
from typing import Any

import anthropic
import canned_tool_use
import pytest
from canned_providers import ANTHROPICS, EVERY, GOOGLES, OPENAIS, Canned
from canned_server import CannedServer, Reply, canned_server
from langchain_anthropic import ChatAnthropic
from planted_leads import Planted
from planted_questions import KEY, SERVICE_KEY, save_key
from with_anthropic import anthropic_answerer

from job_board.database import make_engine, make_sessionmaker
from job_board.on_request.runs import RunServices
from job_board.providers.anthropic import ANTHROPIC, ANTHROPIC_API, MODEL
from job_board.questions.asking import questions_of, take_question
from job_board.questions.limits import MODEL_CALLS
from job_board.questions.model import question_model, reply_seconds
from job_board.questions.prompt import ANSWER_NOW, INSTRUCTIONS
from job_board.questions.runs import answer_question
from job_board.questions.tools import TOOLS

# What each API calls a call that goes back to it, and the call's result.
A_CALL_AND_ITS_RESULT = {
    "anthropic": ("tool_use", "tool_result"),
    "openai": ("function_call", "function_call_output"),
    "google": ("functionCall", "functionResponse"),
}


@pytest.fixture(autouse=True)
def nothing_named_by_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # Either variable would otherwise send a key of Anthropic's to whatever it names.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_URL", "http://127.0.0.1:9")


async def answered(database_url: str, canned: Canned, *replies: Reply) -> CannedServer:
    """What the provider was sent for a question that it answered, in the end, with none."""
    planted = Planted(database_url)
    engine = make_engine(database_url)
    sessions = make_sessionmaker(engine)
    try:
        reader = planted.person()
        save_key(planted, reader, provider=canned.provider.code)
        with canned_server(*replies, canned.said("None of them.")) as server:
            answerer = partial(question_model, canned.provider, base_url=server.url)
            async with sessions() as session:
                asked = await take_question(session, reader.id, "Which pay over $70,000?", None)
            await answer_question(RunServices(sessions, SERVICE_KEY, answerer), asked)
            async with sessions() as session:
                last = (await questions_of(session, reader.id)).last
    finally:
        planted.remove()
        await engine.dispose()
    assert last is not None
    assert [part.model_dump() for part in last.answer or []] == [{"text": "None of them."}]
    return server


async def test_a_whole_run_sends_the_tools_the_cached_instructions_and_a_last_call_without_a_tool(
    migrated_database_url: str,
) -> None:
    looks = [canned_tool_use.tool_use("find_leads", {"pay_at_least": 70_000})] * (MODEL_CALLS - 1)
    server = await answered(migrated_database_url, ANTHROPICS, *looks)

    assert len(server.received) == MODEL_CALLS
    for request in server.received:
        assert request.path == "/v1/messages"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert "x-api-key" not in request.headers
        assert KEY not in json.dumps(request.body)
        assert request.body["model"] == MODEL
        assert request.body["max_tokens"] == 3000
        assert request.body["thinking"] == {"type": "adaptive", "display": "omitted"}
        assert request.body["output_config"] == {"effort": "low"}
        assert request.body["tools"] == list(TOOLS)
        [system] = request.body["system"]
        assert system["text"] == INSTRUCTIONS
        assert system["cache_control"] == {"type": "ephemeral"}
    *earlier, final = [request.body for request in server.received]
    assert all("tool_choice" not in body for body in earlier)
    assert final["tool_choice"] == {"type": "none"}
    assert ANSWER_NOW in json.dumps(final["messages"][-1])


def two_calls(canned: Canned) -> Reply:
    """Both at once, the second without a whole input, as the API can give it.

    OpenAI gives the input as text, which can stop midway. The others give an object.
    """
    reply = canned.calling("find_leads", {"company": "Example Co"})
    if canned is OPENAIS:
        calls = reply.body["output"]
        half = {**calls[-1], "call_id": "call_half", "arguments": '{"company": "Exa'}
    elif canned is GOOGLES:
        calls = reply.body["candidates"][0]["content"]["parts"]
        half = {"functionCall": {"id": "call_half", "name": "find_leads"}}
    else:
        calls = reply.body["content"]
        half = {**calls[-1], "id": "call_half", "input": {}}
    calls.append(half)
    return reply


@pytest.mark.parametrize("canned", EVERY, ids=lambda canned: canned.provider.code)
async def test_every_call_that_goes_back_to_the_model_comes_with_its_result(
    migrated_database_url: str, canned: Canned
) -> None:
    """OpenAI refuses one without, and the question would be paid for and lost."""
    server = await answered(migrated_database_url, canned, two_calls(canned))

    _, second = server.received
    sent = json.dumps(second.body)
    calls, results = (
        sent.count(f'"{word}"') for word in A_CALL_AND_ITS_RESULT[canned.provider.code]
    )
    read = 1 if canned is OPENAIS else 2  # an input that is no whole JSON is no call to run
    assert (calls, results) == (read, read)


async def test_the_model_gives_up_in_its_own_time_goes_to_anthropic_and_hides_the_key() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    async with anthropic_answerer(key) as model:
        assert isinstance(model, ChatAnthropic)
        clients: list[Any] = [model._async_client, model._client]
        assert [str(client.base_url) for client in clients] == [ANTHROPIC_API] * 2
        expected = anthropic.Timeout(reply_seconds(ANTHROPIC), connect=5.0)
        assert [client.timeout for client in clients] == [expected, expected]
        assert [client.max_retries for client in clients] == [0, 0]
        assert key not in repr(model)
