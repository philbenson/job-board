"""What holds of every provider, and a request that shows the tools and lets none be called."""

import secrets
from typing import get_args

from canned_anthropic import canned_anthropic, message

from job_board.interview.tools import TOOLS
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.named import PROVIDERS
from job_board.providers.provider import ChatLimits
from job_board.table_codes import RUN_FAILURES, KeyFailure, ProviderCode

LIMITS = ChatLimits(max_tokens=100, effort="low", timeout_seconds=5.0)


def test_the_lookup_knows_exactly_the_providers_a_key_can_be_for() -> None:
    assert set(get_args(ProviderCode)) == set(PROVIDERS)
    assert all(provider.code == code for code, provider in PROVIDERS.items())


def test_a_run_can_end_in_each_failure_that_stops_a_key() -> None:
    # A run keeps one that is missing as "unexpected", which tells the person nothing of the key.
    assert {*get_args(KeyFailure)} <= {*RUN_FAILURES}


async def test_a_request_can_show_the_tools_and_allow_none_of_them() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    with canned_anthropic(message("Enough said.")) as server:
        chat = ANTHROPIC.chat_model(key, LIMITS, server.url)
        reply = await ANTHROPIC.with_tools_not_to_call(chat, TOOLS).ainvoke("Go on.")

    (sent,) = server.received
    assert sent.body["tool_choice"] == {"type": "none"}
    assert [tool["name"] for tool in sent.body["tools"]] == [tool["name"] for tool in TOOLS]
    assert reply.text == "Enough said."
