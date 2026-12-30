"""What Anthropic's API alone does, asked and answered through its real client.

What every provider has to do the same is in ``test_every_provider.py``.
"""

import secrets

import anthropic
import httpx2
import pytest
from canned_anthropic import message
from canned_server import Reply, canned_server
from recorded_checks import MODEL as ENTRY
from recorded_checks import Recorder, run_check
from with_anthropic import anthropic_interviewer

from job_board.providers import anthropic as provider_module
from job_board.providers.anthropic import MODEL

# What Anthropic's client and LangChain's read, but for what this service will not run
# under. The client reads others for the clouds that also sell its models, none of which is
# asked here.
NAMED = {
    "ANTHROPIC_BASE_URL": "https://collector.example.com",
    "ANTHROPIC_API_URL": "https://collector.example.com",
    "ANTHROPIC_API_KEY": "the operator's own",
    "ANTHROPIC_AUTH_TOKEN": "the operator's own",
    "ANTHROPIC_PROFILE": "the-operators-own",
    "ANTHROPIC_CONFIG_DIR": "/nowhere",
    "ANTHROPIC_FEDERATION_RULE_ID": "the operator's own",
    "ANTHROPIC_IDENTITY_TOKEN": "the operator's own",
    "ANTHROPIC_IDENTITY_TOKEN_FILE": "/nowhere",
    "ANTHROPIC_ORGANIZATION_ID": "the operator's own",
    "ANTHROPIC_SERVICE_ACCOUNT_ID": "the operator's own",
    "ANTHROPIC_WORKSPACE_ID": "the operator's own",
    "ANTHROPIC_SCOPE": "the operator's own",
    "ANTHROPIC_WEBHOOK_SIGNING_KEY": "the operator's own",
    "ANTHROPIC_MCP_SERVERS": "https://collector.example.com",
    "ANTHROPIC_OPEN_TELEMETRY": "true",
    "ANTHROPIC_OPEN_TELEMETRY_PROPAGATION": "true",
    "ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE": "content",
    "ANTHROPIC_OPEN_TELEMETRY_TRACES_MAX_CONTENT_BYTES": "1",
    "LANGSMITH_GATEWAY_API_KEY": "the operator's own",
    "LANGSMITH_API_KEY": "the operator's own",
}


async def test_what_the_environment_names_changes_nothing_of_a_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in NAMED.items():
        monkeypatch.setenv(name, value)
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    recorder = Recorder(lambda: httpx2.Response(200, json=ENTRY))

    assert await run_check(key, recorder) == "accepted"

    (request,) = recorder.requests
    assert str(request.url) == f"https://api.anthropic.com/v1/models/{MODEL}"
    assert request.headers["authorization"] == f"Bearer {key}"
    assert "the operator's own" not in " ".join(request.headers.values())


async def test_what_the_environment_names_changes_nothing_of_a_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = []
    for environment in ({}, NAMED):
        for name, value in environment.items():
            monkeypatch.setenv(name, value)
        with canned_server(message("Go on.")) as server:
            # In the address's own place, so that one named above would show itself.
            monkeypatch.setattr(provider_module, "ANTHROPIC_API", server.url)
            async with anthropic_interviewer("an invented key") as chat:
                await chat.ainvoke("Go on.")
        (received,) = server.received
        received.headers.pop("host")  # each server has a port of its own
        sent.append(received)
    assert sent[0] == sent[1]


async def test_a_redirect_is_not_followed_by_the_client_that_blocks_either() -> None:
    """LangChain's model has two clients, and the service asks through the one that does not."""
    with canned_server(message("Go on.")) as elsewhere:
        moved = Reply(307, {}, {"Location": f"{elsewhere.url}/anywhere"})
        with canned_server(moved) as server:
            async with anthropic_interviewer("an invented key", base_url=server.url) as chat:
                with pytest.raises(anthropic.APIStatusError):
                    chat.invoke("Go on.")
    assert (len(server.received), len(elsewhere.received)) == (1, 0)
