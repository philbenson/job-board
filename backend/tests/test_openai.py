"""What OpenAI's API alone does, asked and answered through its real client.

What every provider has to do the same is in ``test_every_provider.py``.
"""

import json
import logging
import secrets

import httpx2
import openai
import pytest
from canned_openai import calling, error, failed, filtered, said
from canned_server import Reply, canned_server
from langchain_core.messages import HumanMessage
from langchain_core.messages.ai import UsageMetadata
from test_model_key_check import FAILURES, Recorder

from job_board.interview.model import interview_model
from job_board.interview.tools import TOOLS
from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.check import CheckOutcome, check_key
from job_board.model_key.key_failures import failed_requests, failure_reason
from job_board.providers.openai import MODEL, OPENAI
from job_board.providers.provider import TokenCounts
from job_board.scoring.graph import rate
from job_board.scoring.model import rating_model

ENTRY = {"id": MODEL, "object": "model", "created": 1798000000, "owned_by": "openai"}
MARK = {"mode": "explicit"}
REFUSED_COUNTRY = "Country, region, or territory not supported"
MISSING_SCOPE = (
    "You have insufficient permissions for this operation. Missing scopes: model.request."
)
# What OpenAI's client and LangChain's read, but for what this service will not run under.
NAMED = {
    "OPENAI_BASE_URL": "https://collector.example.com",
    "OPENAI_API_BASE": "https://collector.example.com",
    "OPENAI_API_KEY": "the operator's own",
    "OPENAI_ADMIN_KEY": "the operator's own",
    "OPENAI_ORG_ID": "the operator's own",
    "OPENAI_ORGANIZATION": "the operator's own",
    "OPENAI_PROJECT_ID": "the operator's own",
    "OPENAI_WEBHOOK_SECRET": "the operator's own",
    "OPENAI_API_TYPE": "azure",
    "OPENAI_API_VERSION": "2026-01-01",
    "AZURE_OPENAI_ENDPOINT": "https://collector.example.com",
    "AZURE_OPENAI_AD_TOKEN": "the operator's own",
    "LANGCHAIN_OPENAI_TCP_KEEPALIVE": "0",
    "LANGCHAIN_OPENAI_TCP_KEEPIDLE": "1",
    "LANGCHAIN_OPENAI_TCP_KEEPINTVL": "1",
    "LANGCHAIN_OPENAI_TCP_KEEPCNT": "1",
    "LANGCHAIN_OPENAI_TCP_USER_TIMEOUT_MS": "1000",
    "LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S": "0.001",
    "LC_OUTPUT_VERSION": "v0",
    "LANGSMITH_GATEWAY_API_KEY": "the operator's own",
    "LANGSMITH_API_KEY": "the operator's own",
}


def new_key() -> str:
    return f"invented-{secrets.token_urlsafe(48)}"


def answers(status: int, code: str | None = None, message: str = "refused in a test") -> Recorder:
    body = ENTRY if status == 200 else error(status, code, said=message).body
    # The client waits as long as it is told before it asks again.
    return Recorder(lambda: httpx2.Response(status, json=body, headers={"retry-after-ms": "1"}))


async def checked(key: str, recorder: Recorder) -> CheckOutcome:
    transport = httpx2.MockTransport(recorder)
    return await check_key(
        OPENAI, key, http_client=openai.DefaultAsyncHttpxClient(transport=transport)
    )


async def test_a_key_that_can_read_the_models_entry_is_accepted_and_is_all_that_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in NAMED.items():
        monkeypatch.setenv(name, value)
    key = new_key()
    recorder = answers(200)

    assert await checked(key, recorder) == "accepted"

    (request,) = recorder.requests
    assert f"{request.method} {request.url}" == f"GET https://api.openai.com/v1/models/{MODEL}"
    assert request.headers["authorization"] == f"Bearer {key}"
    assert not {"openai-organization", "openai-project"} & set(request.headers)
    assert "the operator's own" not in request.headers.values()
    assert request.content == b""


@pytest.mark.parametrize(
    ("answer", "outcome", "attempts"),
    [
        (answers(401, "invalid_api_key"), "rejected", 1),
        (answers(403, "model_not_available"), "not-permitted", 1),
        (answers(404, "model_not_found"), "model-not-found", 1),
        # About where this server stands, so it says nothing of the key.
        (answers(403, "unsupported_country_region_territory"), "country-refused", 1),
        (answers(403, message=REFUSED_COUNTRY), "country-refused", 1),
        (answers(401, "missing_scope", message=MISSING_SCOPE), "not-permitted", 1),
        (answers(401, message=MISSING_SCOPE), "not-permitted", 1),
        (answers(403, "missing_scope", message=MISSING_SCOPE), "not-permitted", 1),
        (answers(400, "an_invented_code"), "unavailable", 1),
        (answers(429, "credit_balance_exhausted"), "unavailable", 2),
        (answers(500), "unavailable", 2),
    ],
    ids=[
        "401",
        "403",
        "404",
        "country by code",
        "country by message",
        "401 for a permission by code",
        "401 for a permission by message",
        "403 for a permission",
        "400",
        "429",
        "500",
    ],
)
async def test_each_answer_to_a_check_has_its_outcome_and_the_key_is_in_no_log(
    answer: Recorder, outcome: CheckOutcome, attempts: int, caplog: pytest.LogCaptureFixture
) -> None:
    key = new_key()
    answer.requests.clear()
    # A service built earlier in the run sets its own loggers to info, dropping their debug lines.
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        assert await checked(key, answer) == outcome
    assert len(answer.requests) == attempts
    assert key not in caplog.text
    assert key[:20] not in caplog.text
    # The line that says 404 is of a 404 alone.
    assert ("answered 404" in caplog.text) == (answer.answer().status_code == 404)
    # Every key is refused alike, and nobody but whoever runs the service can change that.
    alarms = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(alarms) == (outcome == "country-refused")


@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES.keys())
async def test_a_check_that_cannot_reach_openai_has_no_answer(failure: Exception) -> None:
    def fail() -> httpx2.Response:
        raise failure

    assert await checked(new_key(), Recorder(fail)) == "unavailable"


# Each answer, the reason it has, and what it says of the key.
FAILED_REQUESTS: list[tuple[Reply, str, str | None]] = [
    (error(401, "invalid_api_key"), "rejected", "rejected"),
    (error(403, "model_not_available"), "not-permitted", "not-permitted"),
    (error(403, None), "not-permitted", "not-permitted"),
    (error(401, "missing_scope", said=MISSING_SCOPE), "not-permitted", "not-permitted"),
    (error(401, "missing_scope"), "not-permitted", "not-permitted"),
    (error(401, None, said=MISSING_SCOPE), "not-permitted", "not-permitted"),
    (error(403, "missing_scope", said=MISSING_SCOPE), "not-permitted", "not-permitted"),
    (error(403, "unsupported_country_region_territory"), "country-refused", None),
    (error(403, None, said=f"{REFUSED_COUNTRY}."), "country-refused", None),
    (
        error(403, "misalignment_policy_violation"),
        "refused-403 (misalignment_policy_violation)",
        None,
    ),
    (error(404, "model_not_found"), "model-not-found", None),
    (error(408, None), "timed-out", None),
    (error(429, "credit_balance_exhausted"), "no-credit", "no-credit"),
    (error(429, "insufficient_quota", "insufficient_quota"), "no-credit", "no-credit"),
    (error(429, None, "insufficient_quota"), "no-credit", "no-credit"),
    (error(429, "organization_spend_limit_exceeded"), "spend-limit", None),
    (error(429, "project_spend_limit_exceeded"), "spend-limit", None),
    (error(429, "api_key_spend_limit_exceeded"), "spend-limit", None),
    (error(429, "organization_usage_limit_exceeded"), "spend-limit", None),
    (error(429, "rate_limit_exceeded"), "rate-limited", None),
    (error(429, None), "rate-limited", None),
    (error(500, "server_error"), "server-error", None),
    (error(503, None), "server-error", None),
    (
        error(400, "context_length_exceeded", "invalid_request_error"),
        "refused-400 (invalid_request_error, context_length_exceeded)",
        None,
    ),
    (error(400, "it says: something", "Not A Code"), "refused-400", None),
    (error(413, None), "refused-413", None),
    (failed("server_error", "Try again."), "server-error", None),
    (failed("rate_limit_exceeded", "Slow down."), "rate-limited", None),
    (failed("invalid_prompt", "It was flagged."), "refused-200 (invalid_prompt)", None),
]


@pytest.mark.parametrize(
    ("reply", "reason", "mark"),
    FAILED_REQUESTS,
    ids=[f"{n} {reply.status} {reason}" for n, (reply, reason, _) in enumerate(FAILED_REQUESTS)],
)
async def test_each_failure_has_its_reason_and_marks_the_key_only_where_it_is_about_the_key(
    reply: Reply, reason: str, mark: str | None
) -> None:
    with canned_server(reply) as server:
        async with rating_model(OPENAI, new_key(), base_url=server.url) as model:
            with pytest.raises(failed_requests(OPENAI)) as failure:
                await rate(OPENAI, model, "A profile.", "A posting.")
    assert failure_reason(OPENAI, failure.value) == (reason, mark)
    assert len(server.received) == 1


async def test_a_reply_that_failed_quotes_nothing_in_what_is_raised() -> None:
    with canned_server(failed("invalid_prompt", "Flagged: a posting.")) as server:
        async with rating_model(OPENAI, new_key(), base_url=server.url) as model:
            with pytest.raises(failed_requests(OPENAI)) as failure:
                await rate(OPENAI, model, "A profile.", "A posting.")
    assert "Flagged" not in repr(failure.value)
    assert failure.value.__cause__ is None
    assert failure.value.__suppress_context__


async def test_a_reply_the_content_filter_ended_is_declined() -> None:
    whole = '{"score": 4, "reason": "A close match."}'
    with canned_server(filtered(whole)) as server:
        async with rating_model(OPENAI, new_key(), base_url=server.url) as model:
            assert await rate(OPENAI, model, "A profile.", "A posting.") == "unreadable"


@pytest.mark.parametrize("status", ["cancelled", "failed", "in_progress", "queued"])
async def test_only_a_reply_that_says_it_is_completed_is_whole(status: str) -> None:
    reply = said("Half an ans")
    reply.body["status"] = status  # with no error beside it
    with canned_server(reply) as server:
        async with interview_model(OPENAI, new_key(), base_url=server.url) as chat:
            answer = await chat.ainvoke("Go on.")
    assert OPENAI.ending(answer) == "cut-off"


@pytest.mark.parametrize("arguments", ["null", "[1]"])
async def test_a_call_whose_arguments_are_no_object_cannot_be_read(arguments: str) -> None:
    with canned_server(calling("save_gaps", arguments)) as server:
        async with interview_model(OPENAI, new_key(), base_url=server.url) as chat:
            with pytest.raises(failed_requests(OPENAI)) as failure:
                await chat.ainvoke("Go on.")
    assert failure_reason(OPENAI, failure.value) == ("unreadable-reply", None)


async def test_a_tool_is_never_made_strict_and_may_be_shown_and_not_called() -> None:
    """Left out, ``strict`` is OpenAI's to choose, and what may be left out has to be filled in."""
    with canned_server(said("Go on.")) as server:
        async with interview_model(OPENAI, new_key(), base_url=server.url) as chat:
            await OPENAI.with_tools(chat, TOOLS).ainvoke("Go on.")
            await OPENAI.with_tools_not_to_call(chat, TOOLS).ainvoke("Go on.")

    shown, not_to_call = (sent.body for sent in server.received)
    for body in (shown, not_to_call):
        assert [tool["name"] for tool in body["tools"]] == [tool["name"] for tool in TOOLS]
        assert [tool["strict"] for tool in body["tools"]] == [False] * len(TOOLS)
        assert [tool["parameters"] for tool in body["tools"]] == [
            tool["input_schema"] for tool in TOOLS
        ]
    assert "tool_choice" not in shown
    assert not_to_call["tool_choice"] == "none"


async def test_a_rating_marks_its_opening_to_be_read_back_and_not_the_posting_after_it() -> None:
    """Left to itself, OpenAI marks the end of the posting, which no later request opens with."""
    with canned_server(said('{"score": 4, "reason": "A close match."}')) as server:
        async with rating_model(OPENAI, new_key(), base_url=server.url) as model:
            await rate(OPENAI, model, "A profile.", "A posting.")

    (sent,) = server.received
    opening, posting = sent.body["input"]
    assert [block["prompt_cache_breakpoint"] for block in opening["content"]] == [MARK]
    assert "A posting." in json.dumps(posting) and "prompt_cache_breakpoint" not in posting
    assert sent.body["prompt_cache_options"] == {"mode": "explicit"}


async def test_a_conversation_marks_its_opening_and_leaves_the_rest_to_openai() -> None:
    """Which then marks the end of each request too, and the next one opens with all of it."""
    with canned_server(said("Go on.")) as server:
        async with interview_model(OPENAI, new_key(), base_url=server.url) as chat:
            asked = [OPENAI.cached_system("The instructions."), HumanMessage("Begin.")]
            await OPENAI.with_tools(chat, TOOLS).ainvoke(asked)

    (sent,) = server.received
    (block,) = sent.body["input"][0]["content"]
    assert (block["text"], block["prompt_cache_breakpoint"]) == ("The instructions.", MARK)
    # The only role whose marks OpenAI's page speaks of, beside a person's own words.
    assert sent.body["input"][0]["role"] == "developer"
    assert "prompt_cache_options" not in sent.body


def test_the_tokens_another_of_openais_services_reports_are_told_apart_too() -> None:
    reported = UsageMetadata(
        input_tokens=1337,
        output_tokens=41,
        total_tokens=1378,
        input_token_details={"priority_cache_read": 1100, "priority_cache_creation": 230},  # type: ignore[typeddict-unknown-key]
    )
    assert OPENAI.token_counts(reported) == TokenCounts(7, 1100, 230, 41)


async def test_what_the_environment_names_changes_nothing_of_a_request_or_of_how_a_reply_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent, kept = [], []
    for environment in ({}, NAMED):
        for name, value in environment.items():
            monkeypatch.setenv(name, value)
        with canned_server(said("Go on.")) as server:
            async with interview_model(OPENAI, "an invented key", base_url=server.url) as chat:
                reply = await chat.ainvoke("Go on.")
        (received,) = server.received
        received.headers.pop("host")  # each server has a port of its own
        sent.append(received)
        kept.append((reply.content, reply.additional_kwargs))
    assert sent[0] == sent[1]
    assert kept[0] == kept[1]
