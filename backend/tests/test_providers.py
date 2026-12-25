"""What holds of every provider, and a request that shows the tools and lets none be called."""

import secrets
from typing import get_args

from canned_anthropic import canned_anthropic, message
from resume_service import run

from job_board.interview.tools import TOOLS
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.named import PROVIDERS
from job_board.providers.provider import ChatLimits, ProviderCode

LIMITS = ChatLimits(max_tokens=100, effort="low", timeout_seconds=5.0)


def test_the_table_the_routes_and_the_lookup_know_the_same_providers(
    migrated_database_url: str,
) -> None:
    (check,) = run(
        migrated_database_url,
        "SELECT pg_get_constraintdef(oid) AS definition FROM pg_constraint "
        "WHERE conrelid = 'model_keys'::regclass AND conname = 'ck_model_keys_provider_is_known'",
    )
    in_the_table = set(check.definition.split("'")[1::2])

    assert in_the_table == set(get_args(ProviderCode)) == set(PROVIDERS)
    assert all(provider.code == code for code, provider in PROVIDERS.items())


async def test_a_request_can_show_the_tools_and_allow_none_of_them() -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    with canned_anthropic(message("Enough said.")) as server:
        chat = ANTHROPIC.chat_model(key, LIMITS, server.url)
        reply = await ANTHROPIC.with_tools_not_to_call(chat, TOOLS).ainvoke("Go on.")

    (sent,) = server.received
    assert sent.body["tool_choice"] == {"type": "none"}
    assert [tool["name"] for tool in sent.body["tools"]] == [tool["name"] for tool in TOOLS]
    assert reply.text == "Enough said."
