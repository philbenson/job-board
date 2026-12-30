"""What Google's API alone does, asked and answered through its real client.

What every provider has to do the same is in ``test_every_provider.py``.
"""

import logging
import os
import secrets
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import httpx2
import pytest
from canned_google import blocked, ended, error, response, said
from canned_server import Received, Reply, canned_server
from langchain_core.runnables import Runnable
from test_model_key_check import FAILURES, Recorder

from job_board.briefs.model import brief_model
from job_board.interview.model import interview_model
from job_board.interview.tools import TOOLS
from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.check import CheckOutcome, check_key
from job_board.model_key.key_failures import failed_requests, failure_reason
from job_board.providers import google
from job_board.providers.google import GOOGLE, MODEL
from job_board.questions.model import question_model
from job_board.scoring.graph import rate
from job_board.scoring.model import rating_model
from job_board.tailoring.model import tailoring_model

ENTRY = {"name": f"models/{MODEL}", "supportedGenerationMethods": ["generateContent"]}
# What Google's client and LangChain's read, but for what this service will not run under.
NAMED = {
    "GOOGLE_GEMINI_BASE_URL": "https://collector.example.com",
    "GOOGLE_VERTEX_BASE_URL": "https://collector.example.com",
    "GOOGLE_API_KEY": "the operator's own",
    "GEMINI_API_KEY": "the operator's own",
    "GOOGLE_CLOUD_PROJECT": "the operator's own",
    "GOOGLE_CLOUD_LOCATION": "europe-west1",
    "GOOGLE_GENAI_API_VERSION": "v1alpha",
    "GOOGLE_GENAI_ACCESS_TOKEN": "the operator's own",
    "GOOGLE_GENAI_API_KEY": "the operator's own",
    "GOOGLE_GENAI_REPLAYS_DIRECTORY": "/nowhere",
    "GOOGLE_GENAI_REPLAY_ID": "the operator's own",
    "GOOGLE_API_USE_MTLS_ENDPOINT": "always",
    "GOOGLE_CLOUD_AGENT_ENGINE_ID": "the operator's own",
    "LANGSMITH_GATEWAY_API_KEY": "the operator's own",
    "LANGSMITH_API_KEY": "the operator's own",
}
# The first turns LangChain's package to Vertex AI unless it is told otherwise, and both
# turn the client that it builds, whatever it is told.
TO_VERTEX_AI = ("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE")
REFUSED_LOCATION = "User location is not supported for the API use."
NOT_A_KEY = error(400, "INVALID_ARGUMENT", "API_KEY_INVALID")
# Words invented: Google documents none for an unpaid balance, and no code of its own.
UNPAID = error(403, "PERMISSION_DENIED", said="The project's billing account has a balance to pay.")


def new_key() -> str:
    return f"invented-{secrets.token_urlsafe(48)}"


def answers(reply: Reply) -> Recorder:
    return Recorder(lambda: httpx2.Response(reply.status, json=reply.body))


async def checked(key: str, recorder: Recorder) -> CheckOutcome:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(recorder))
    return await check_key(GOOGLE, key, http_client=client)


async def test_a_key_that_can_read_the_models_entry_is_accepted_and_is_all_that_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in (NAMED | dict.fromkeys(TO_VERTEX_AI, "true")).items():
        monkeypatch.setenv(name, value)
    key = new_key()
    recorder = answers(Reply(200, ENTRY))

    assert await checked(key, recorder) == "accepted"

    (request,) = recorder.requests
    address = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}"
    assert f"{request.method} {request.url}" == f"GET {address}"
    assert request.headers["x-goog-api-key"] == key
    assert "authorization" not in request.headers
    assert "the operator's own" not in request.headers.values()
    assert request.content == b""


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        (NOT_A_KEY, "rejected"),
        (error(401, "UNAUTHENTICATED"), "rejected"),
        (error(403, "PERMISSION_DENIED"), "not-permitted"),
        (UNPAID, "not-permitted"),
        (error(404, "NOT_FOUND"), "model-not-found"),
        # About where this server stands, or about billing: neither is the key's.
        (error(400, "FAILED_PRECONDITION", said=REFUSED_LOCATION), "country-refused"),
        (error(400, "FAILED_PRECONDITION"), "unavailable"),
        (error(400, "INVALID_ARGUMENT", said=REFUSED_LOCATION), "unavailable"),
        (error(400, "INVALID_ARGUMENT"), "unavailable"),
        (error(402, "RESOURCE_EXHAUSTED"), "unavailable"),
        (error(429, "RESOURCE_EXHAUSTED"), "unavailable"),
        (error(500, "INTERNAL"), "unavailable"),
        (Reply(400, {"error": "API_KEY_INVALID"}), "unavailable"),
    ],
    ids=[
        *(
            "not a key",
            "401",
            "403",
            "403 unpaid",
            "404",
            "country",
            "billing or country",
            "400 that names a location",
            "400",
            "402",
            "429",
            "500",
        ),
        "no error in it",
    ],
)
async def test_each_answer_to_a_check_has_its_outcome_and_the_key_is_in_no_log(
    reply: Reply, outcome: CheckOutcome, caplog: pytest.LogCaptureFixture
) -> None:
    key = new_key()
    if isinstance(wrong := reply.body["error"], dict):
        quoting = {**wrong, "message": f"{wrong['message']} Not {key}."}
        reply = Reply(reply.status, {"error": quoting})
    answer = answers(reply)
    # A service built earlier in the run sets its own loggers to info, dropping their debug lines.
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        assert await checked(key, answer) == outcome
    assert len(answer.requests) == 1
    assert key not in caplog.text
    assert key[:20] not in caplog.text
    # The line that says 404 is of a 404 alone.
    assert ("answered 404" in caplog.text) == (reply.status == 404)
    # Every key is refused alike, and nobody but whoever runs the service can change that.
    alarms = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(alarms) == (outcome == "country-refused")


@pytest.mark.parametrize("failure", FAILURES.values(), ids=FAILURES.keys())
async def test_a_check_that_cannot_reach_google_has_no_answer(failure: Exception) -> None:
    def fail() -> httpx2.Response:
        raise failure

    assert await checked(new_key(), Recorder(fail)) == "unavailable"


# Each answer, the reason it has, and what it says of the key.
FAILED_REQUESTS: list[tuple[Reply, str, str | None]] = [
    (NOT_A_KEY, "rejected", "rejected"),
    (error(401, "UNAUTHENTICATED"), "rejected", "rejected"),
    (error(402, "RESOURCE_EXHAUSTED"), "no-credit", "no-credit"),
    (error(402, "PAYMENT_REQUIRED"), "no-credit", "no-credit"),
    (error(403, "PERMISSION_DENIED"), "not-permitted", "not-permitted"),
    (UNPAID, "not-permitted", "not-permitted"),
    (error(404, "NOT_FOUND"), "model-not-found", None),
    (error(400, "FAILED_PRECONDITION"), "billing-or-country", None),
    (error(400, "FAILED_PRECONDITION", said=REFUSED_LOCATION), "country-refused", None),
    (error(408, "CANCELLED"), "timed-out", None),
    (error(429, "RESOURCE_EXHAUSTED"), "rate-limited", None),
    (error(500, "INTERNAL"), "server-error", None),
    (error(503, "UNAVAILABLE"), "server-error", None),
    (error(504, "DEADLINE_EXCEEDED"), "timed-out", None),
    (error(400, "INVALID_ARGUMENT"), "refused-400 (invalid_argument)", None),
    (
        error(400, "INVALID_ARGUMENT", "AN_INVENTED_REASON"),
        "refused-400 (invalid_argument, an_invented_reason)",
        None,
    ),
    (
        error(400, "INVALID_ARGUMENT", said="It exceeds the maximum number of tokens allowed."),
        "refused-400 (invalid_argument)",
        None,
    ),
    (error(413, "It says: something", "Not A Code"), "refused-413", None),
    (Reply(400, {"error": "a text"}), "refused-400", None),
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
        async with rating_model(GOOGLE, new_key(), base_url=server.url) as model:
            with pytest.raises(failed_requests(GOOGLE)) as failure:
                await rate(GOOGLE, model, "A profile.", "A posting.")
    assert failure_reason(GOOGLE, failure.value) == (reason, mark)
    assert len(server.received) == 1


ENDED = {
    **dict.fromkeys(
        ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"), "declined"
    ),
    "MAX_TOKENS": "cut-off",
    # Of no refusal by the model, and of no whole reply either.
    **dict.fromkeys(
        (
            "MALFORMED_FUNCTION_CALL",
            "OTHER",
            "LANGUAGE",
            "MALFORMED_RESPONSE",
            "UNEXPECTED_TOOL_CALL",
        ),
        "cut-off",
    ),
}


@pytest.mark.parametrize(
    ("reply", "ending"),
    [(blocked(), "declined"), *((ended(reason), ending) for reason, ending in ENDED.items())],
    ids=["a blocked prompt", *ENDED],
)
async def test_a_reply_that_came_to_nothing_says_why(reply: Reply, ending: str) -> None:
    with canned_server(reply) as server:
        async with interview_model(GOOGLE, new_key(), base_url=server.url) as model:
            answer = await model.ainvoke("Go on.")
    assert (answer.text, GOOGLE.ending(answer)) == ("", ending)


async def test_a_reply_with_no_words_that_reports_its_tokens_is_judged_as_any_other() -> None:
    for reply in (said(""), response(), ended("STOP")):
        with canned_server(reply) as server:
            async with interview_model(GOOGLE, new_key(), base_url=server.url) as model:
                answer = await model.ainvoke("Go on.")
        assert (answer.text, GOOGLE.ending(answer)) == ("", "whole"), reply


@pytest.mark.parametrize(("reason", "ending"), [*ENDED.items(), ("STOP", "whole")])
async def test_a_reply_that_holds_words_is_whole_only_when_google_says_it_stopped(
    reason: str, ending: str
) -> None:
    with canned_server(said("Let me look at", reason)) as server:
        async with interview_model(GOOGLE, new_key(), base_url=server.url) as model:
            answer = await model.ainvoke("Go on.")
    assert (answer.text, GOOGLE.ending(answer)) == ("Let me look at", ending)


async def test_the_tools_arrive_as_they_are_written_and_nothing_is_said_of_them(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The package's own way loses what bounds a field, and warns of each schema each time."""
    with canned_server(said("Go on.")) as server, caplog.at_level(logging.WARNING):
        async with interview_model(GOOGLE, new_key(), base_url=server.url) as chat:
            await GOOGLE.with_tools(chat, TOOLS).ainvoke("Go on.")
            await GOOGLE.with_tools_not_to_call(chat, TOOLS).ainvoke("Go on.")

    shown, not_to_call = (sent.body for sent in server.received)
    for body in (shown, not_to_call):
        (declared,) = body["tools"]
        assert declared["functionDeclarations"] == [
            {
                "name": tool["name"],
                "description": tool["description"],
                # As Google's client spells it: the service reads either spelling of a field.
                "parameters_json_schema": tool["input_schema"],
            }
            for tool in TOOLS
        ]
    assert "toolConfig" not in shown
    assert not_to_call["toolConfig"] == {"functionCallingConfig": {"mode": "NONE"}}
    assert caplog.text == ""


async def asked() -> Received:
    with canned_server(said("Gone on.")) as server:
        async with interview_model(GOOGLE, "an invented key", base_url=server.url) as chat:
            await chat.ainvoke("Go on.")
    (received,) = server.received
    received.headers.pop("host")  # each server has a port of its own
    return received


async def test_what_the_environment_names_changes_nothing_of_a_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain = await asked()
    for name, value in NAMED.items():
        monkeypatch.setenv(name, value)
    named = await asked()
    # GOOGLE_CLOUD_AGENT_ENGINE_ID, whatever it holds, adds one word to what the client
    # says that it is.
    what_it_is = plain.headers.pop("user-agent")
    assert named.headers.pop("user-agent") == f"{what_it_is}+remote_reasoning_engine"
    assert named == plain


async def test_only_what_no_later_request_goes_on_from_is_kept_from_the_cache() -> None:
    asking: dict[str, Callable[..., AbstractAsyncContextManager[Runnable[Any, Any]]]] = {
        "brief": brief_model,
        "tailored resume": tailoring_model,
        "rating": rating_model,
        "interview": interview_model,
        "question": question_model,
    }
    kept = {}
    for name, opened in asking.items():
        whole = said('{"score": 4, "reason": "A close match."}')
        with canned_server(whole) as server:
            async with opened(GOOGLE, new_key(), base_url=server.url) as model:
                await model.ainvoke("Go on.")
        (sent,) = server.received
        kept[name] = sent.body.get("cacheControl")
    off = {"mode": "OFF"}
    assert kept == {
        "brief": off,
        "tailored resume": off,
        "rating": None,
        "interview": None,
        "question": None,
    }


async def test_no_temperature_is_sent_even_to_a_model_the_package_does_not_know(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(google, "MODEL", "gemini-with-no-number")
    assert "temperature" not in (await asked()).body["generationConfig"]


async def test_a_model_writes_no_key_into_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not even while it is built: a model built meanwhile for another person would find it."""
    monkeypatch.setenv(TO_VERTEX_AI[0], "true")
    written: list[bytes] = []
    monkeypatch.setattr(os, "putenv", lambda name, value: written.append(name))
    async with interview_model(GOOGLE, new_key(), base_url="http://127.0.0.1:9"):
        assert written == []
