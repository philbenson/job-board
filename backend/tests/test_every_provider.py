"""What the service counts on from a provider, asked of each through its real client.

A provider's own answers are in its own module of canned ones; what each test
says of them is the same for all. What only one provider does is in a file of
its own beside this one.
"""

import asyncio
import json
import logging
import secrets
from dataclasses import replace

import pytest
from canned_providers import ANTHROPICS, CLOSED_BY_WHOEVER_BUILT, EVERY, OPENAIS, Canned
from canned_server import Received, Reply, canned_server
from langchain_core.load import dumpd
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolCall
from langchain_core.messages.tool import invalid_tool_call

from job_board.interview.model import interview_model
from job_board.interview.tools import TOOLS
from job_board.model_errors import failed_requests, failure_reason
from job_board.model_key.check import check_key
from job_board.providers.provider import ChatLimits
from job_board.scoring.graph import rate
from job_board.scoring.model import Rating, rating_model

PROFILE = "Wants work in Lisbon."
POSTING = "A platform engineer in Porto."
GAPS = {"apply_with": ["Kubernetes"], "trade_offs": []}
WHOLE = json.dumps({"score": 4, "reason": "A close match."})
HALF = '{"score": 4, "reason": "A close'


every_provider = pytest.mark.parametrize(
    "canned", EVERY, ids=[canned.provider.code for canned in EVERY]
)
closed_by_whoever_built = pytest.mark.parametrize(
    "canned",
    CLOSED_BY_WHOEVER_BUILT,
    ids=[canned.provider.code for canned in CLOSED_BY_WHOEVER_BUILT],
)


def new_key() -> str:
    return f"invented-{secrets.token_urlsafe(48)}"


async def rated(canned: Canned, *replies: Reply, key: str | None = None) -> object:
    with canned_server(*replies) as server:
        async with rating_model(canned.provider, key or new_key(), base_url=server.url) as model:
            return await rate(canned.provider, model, PROFILE, POSTING)


def places_of(key: str, sent: Received) -> list[str]:
    """Where in a request the key is, by the name of each header, and its path or body."""
    return [
        *(name for name, value in sent.headers.items() if key in value),
        *(["path"] if key in sent.path else []),
        *(["body"] if key in json.dumps(sent.body) else []),
    ]


@every_provider
async def test_a_posting_is_rated_by_one_request_that_holds_the_key_once(canned: Canned) -> None:
    key = new_key()
    with canned_server(canned.said(WHOLE)) as server:
        async with rating_model(canned.provider, key, base_url=server.url) as model:
            rating = await rate(canned.provider, model, PROFILE, POSTING)

    assert rating == Rating(score=4, reason="A close match.")
    (sent,) = server.received
    assert len(places_of(key, sent)) == 1
    assert not {"path", "body"} & {*places_of(key, sent)}
    assert PROFILE in json.dumps(sent.body)
    assert POSTING in json.dumps(sent.body)


@every_provider
async def test_a_reply_that_is_no_rating_says_why(canned: Canned) -> None:
    for reply, why in (
        (canned.cut_off(HALF), "cut-off"),
        (canned.cut_off(""), "cut-off"),
        (canned.declined(), "unreadable"),
        (canned.said(""), "unreadable"),
        (canned.said(HALF), "unreadable"),
        (canned.said('{"score": 9, "reason": "Too good."}'), "unreadable"),
    ):
        assert await rated(canned, reply) == why, reply


@every_provider
async def test_a_reply_says_how_it_ended(canned: Canned) -> None:
    for reply, ending in (
        (canned.said("Where will you work?"), "whole"),
        (canned.calling("save_gaps", GAPS), "whole"),
        (canned.cut_off("Where will"), "cut-off"),
        (canned.declined(), "declined"),
    ):
        with canned_server(reply) as server:
            async with interview_model(canned.provider, new_key(), base_url=server.url) as chat:
                answer = await canned.provider.with_tools(chat, TOOLS).ainvoke("Go on.")
        assert canned.provider.ending(answer) == ending, reply


@every_provider
def test_a_reply_with_a_broken_call_and_no_whole_one_counts_as_cut_off(canned: Canned) -> None:
    """Its words alone would read as an answer, or as a question, that the model never gave."""
    broken = invalid_tool_call(name="save_gaps", args='{"apply_with": ["Ku', id="call_1")
    whole = ToolCall(name="save_gaps", args=GAPS, id="call_2")
    for calls, ending in (([], "cut-off"), ([whole], "whole")):
        reply = AIMessage("Noted. What pay?", tool_calls=calls, invalid_tool_calls=[broken])
        assert canned.provider.ending(reply) == ending


@every_provider
async def test_a_reply_that_calls_a_tool_gives_its_name_and_arguments(canned: Canned) -> None:
    with canned_server(canned.calling("save_gaps", GAPS)) as server:
        async with interview_model(canned.provider, new_key(), base_url=server.url) as chat:
            answer = await canned.provider.with_tools(chat, TOOLS).ainvoke("Go on.")
    (call,) = answer.tool_calls
    assert (call["name"], call["args"]) == ("save_gaps", GAPS)
    assert call["id"]


@every_provider
async def test_each_token_is_counted_as_the_one_kind_it_is_billed_as(canned: Canned) -> None:
    with canned_server(canned.said("Where will you work?")) as server:
        async with interview_model(canned.provider, new_key(), base_url=server.url) as model:
            answer = await model.ainvoke("Go on.")
    assert answer.usage_metadata is not None
    counts = canned.provider.token_counts(answer.usage_metadata)
    kinds = (counts.input, counts.cache_read, counts.cache_write, counts.output)
    assert kinds == canned.kinds


@every_provider
async def test_a_reply_names_the_model_that_wrote_it(canned: Canned) -> None:
    """Where the count of the requests looks for another than the one it asked."""
    reply = canned.said("Where will you work?")
    reply.body = json.loads(json.dumps(reply.body).replace(canned.provider.model, "another-model"))
    with canned_server(reply) as server:
        async with interview_model(canned.provider, new_key(), base_url=server.url) as model:
            answer = await model.ainvoke("Go on.")
    assert answer.response_metadata["model_name"] == "another-model"


@every_provider
async def test_a_failed_request_is_sent_once(canned: Canned) -> None:
    for status, reason in ((500, "server-error"), (429, "rate-limited"), (503, "server-error")):
        with canned_server(canned.error(status, "refused in a test")) as server:
            async with rating_model(canned.provider, new_key(), base_url=server.url) as model:
                with pytest.raises(failed_requests(canned.provider)) as failed:
                    await rate(canned.provider, model, PROFILE, POSTING)
        assert failure_reason(canned.provider, failed.value) == (reason, None)
        assert len(server.received) == 1, status


@every_provider
async def test_a_success_that_is_no_json_is_the_providers_failure(canned: Canned) -> None:
    """A gateway in front of a provider sends its own page, or half a reply, as a success."""
    whole = json.dumps(canned.said(WHOLE).body).encode()
    for reply in (
        Reply(200, {}, raw=whole[: len(whole) // 2]),
        Reply(200, {}, raw=b"<html>Try again later.</html>"),
    ):
        with pytest.raises(failed_requests(canned.provider)) as failure:
            await rated(canned, reply)
        assert failure_reason(canned.provider, failure.value) == ("server-error", None), reply
        assert failure.value.__suppress_context__  # what could not be read may quote the reply


@every_provider
async def test_json_that_is_no_reply_has_a_reason_of_its_own_and_its_error_is_logged_by_kind(
    canned: Canned, caplog: pytest.LogCaptureFixture
) -> None:
    """As a reply would be, were the client's package to stop knowing the shape of one."""
    for raw in (b'{"answer": "of an unknown shape"}', b"{}", b"[]", b"null", b'"a text"'):
        caplog.clear()
        with pytest.raises(failed_requests(canned.provider)) as failure:
            await rated(canned, Reply(200, {}, raw=raw))
        assert failure_reason(canned.provider, failure.value) == ("unreadable-reply", None), raw
        assert failure.value.__suppress_context__
        (said,) = [r.getMessage() for r in caplog.records if r.name.startswith("job_board")]
        assert said == f"a reply that came could not be read: {failure.value}"
        assert str(failure.value).isidentifier()  # the kind of the error, and no word of it


# What something in front of a provider's API may answer in its place. It judges the address
# that asked, and never saw a key.
NOT_THE_PROVIDERS = (
    Reply(0, {}, {"Content-Type": "text/html"}, raw=b"<html>Access denied.</html>"),
    Reply(0, {}, raw=b""),
    Reply(0, {"message": "Forbidden"}),
    Reply(0, {"type": "forbidden"}),
)


@every_provider
async def test_a_refusal_that_is_not_the_providers_own_says_nothing_of_the_key(
    canned: Canned, monkeypatch: pytest.MonkeyPatch
) -> None:
    for status in (401, 403):
        for block in NOT_THE_PROVIDERS:
            reply = replace(block, status=status)
            with pytest.raises(failed_requests(canned.provider)) as failure:
                await rated(canned, reply)
            assert failure_reason(canned.provider, failure.value) == (f"blocked-{status}", None)
            with canned_server(reply) as server:
                monkeypatch.setattr(*canned.address, server.url)
                assert await check_key(canned.provider, new_key()) == "unavailable"


@every_provider
async def test_an_unpaid_answer_that_is_not_the_providers_own_says_nothing_of_the_key(
    canned: Canned,
) -> None:
    """OpenAI documents no 402, so any is a refusal like another, with the word that came."""
    expected = "refused-402" if canned is OPENAIS else "blocked-402"
    for block in NOT_THE_PROVIDERS:
        with pytest.raises(failed_requests(canned.provider)) as failure:
            await rated(canned, replace(block, status=402))
        reason, of_the_key = failure_reason(canned.provider, failure.value)
        assert (reason.partition(" ")[0], of_the_key) == (expected, None), block


@pytest.mark.parametrize("canned", [ANTHROPICS, OPENAIS], ids=["anthropic", "openai"])
async def test_a_page_that_says_it_is_one_cannot_be_told_from_an_unknown_reply(
    canned: Canned,
) -> None:
    """The two clients hand it over as text, which their packages trip on as on anything else."""
    page = Reply(200, {}, {"Content-Type": "text/html"}, raw=b"<html>Try again later.</html>")
    with pytest.raises(failed_requests(canned.provider)) as failure:
        await rated(canned, page)
    assert failure_reason(canned.provider, failure.value) == ("unreadable-reply", None)


class OfNoKnownKind(BaseMessage):
    type: str = "of no known kind"


@every_provider
async def test_a_request_that_cannot_be_made_is_no_failure_of_the_provider(
    canned: Canned,
) -> None:
    with canned_server(canned.said(WHOLE)) as server:
        async with interview_model(canned.provider, new_key(), base_url=server.url) as chat:
            with pytest.raises((KeyError, TypeError, ValueError)) as failure:
                await chat.ainvoke([OfNoKnownKind(content="Go on.")])
    assert server.received == []
    assert not isinstance(failure.value, failed_requests(canned.provider))


@every_provider
async def test_nothing_an_error_quotes_is_in_its_reason_or_a_log(
    canned: Canned, caplog: pytest.LogCaptureFixture
) -> None:
    key = new_key()
    for status in (400, 401, 402, 403, 404, 408, 409, 413, 418, 422, 429, 500):
        with (
            canned_server(canned.error(status, f"Refused {key}: {PROFILE}")) as server,
            caplog.at_level(logging.INFO),
        ):
            async with rating_model(canned.provider, key, base_url=server.url) as model:
                with pytest.raises(failed_requests(canned.provider)) as failed:
                    await rate(canned.provider, model, PROFILE, POSTING)
        reason, _ = failure_reason(canned.provider, failed.value)
        for said in (reason, caplog.text):
            assert key not in said, status
            assert PROFILE not in said, status


@every_provider
async def test_a_request_that_gets_no_answer_says_which_silence_it_was(
    canned: Canned, closed_port: int, silent_port: int
) -> None:
    async def asked(base_url: str) -> str:
        async with rating_model(
            canned.provider, new_key(), base_url=base_url, timeout_seconds=0.2
        ) as model:
            with pytest.raises(failed_requests(canned.provider)) as failed:
                await rate(canned.provider, model, PROFILE, POSTING)
            return failure_reason(canned.provider, failed.value)[0]

    assert await asked(f"http://127.0.0.1:{closed_port}") == "connection-error"
    assert await asked(f"http://127.0.0.1:{silent_port}") == "timed-out"


@every_provider
async def test_a_connection_that_never_completes_is_given_up_long_before_a_slow_reply(
    canned: Canned, silent_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(canned.connects_in, "CONNECT_SECONDS", 0.2)
    url = f"https://127.0.0.1:{silent_port}"  # accepted, its encryption never agreed
    async with interview_model(canned.provider, new_key(), base_url=url) as chat:
        with pytest.raises(failed_requests(canned.provider)) as failed:
            async with asyncio.timeout(20):
                await chat.ainvoke("Go on.")
        assert failure_reason(canned.provider, failed.value)[0] == "connection-error"


@closed_by_whoever_built  # Anthropic's client follows one, which nothing here has changed
async def test_a_key_is_not_taken_along_by_a_redirect(
    canned: Canned, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = canned.provider.code
    with canned_server(canned.said(WHOLE)) as elsewhere:
        moved = Reply(307, {}, {"Location": f"{elsewhere.url}/anywhere"})
        with canned_server(moved) as server:
            async with rating_model(canned.provider, new_key(), base_url=server.url) as model:
                with pytest.raises(failed_requests(canned.provider)) as failed:
                    await rate(canned.provider, model, PROFILE, POSTING)
                monkeypatch.setattr(f"job_board.providers.{code}.{code.upper()}_API", server.url)
                assert await check_key(canned.provider, new_key()) == "unavailable"
    assert failure_reason(canned.provider, failed.value) == ("refused-307", None)
    assert (len(server.received), len(elsewhere.received)) == (2, 0)


@every_provider
async def test_a_model_shows_its_key_in_none_of_its_forms(canned: Canned) -> None:
    key = new_key()
    async with interview_model(canned.provider, key, base_url="http://127.0.0.1:9") as chat:
        for form in (repr(chat), str(chat), str(dumpd(chat)), str(chat.model_dump())):
            assert key not in form


@closed_by_whoever_built
async def test_a_model_leaves_no_connection_open_however_its_use_ends(canned: Canned) -> None:
    with canned_server(canned.said("Where will you work?"), keeps_open=True) as server:
        with pytest.raises(LookupError):
            async with (
                interview_model(canned.provider, new_key(), base_url=server.url) as first,
                interview_model(canned.provider, new_key(), base_url=server.url) as second,
            ):
                await first.ainvoke("Go on.")
                await second.ainvoke("Go on.")
                assert await server.left_with(2)
                raise LookupError
        assert await server.left_with(0)


@every_provider
def test_batches_in_event_loops_of_their_own_each_get_their_answers(canned: Canned) -> None:
    """As a scoring function's process runs them, one after another."""
    limits = ChatLimits(max_tokens=100, effort="low", timeout_seconds=5, closes_connection=True)

    async def batch(url: str) -> list[str]:
        chat = canned.provider.chat_model(new_key(), limits, url)
        replies: list[str] = [(await chat.ainvoke("Go on.")).text for _ in "ab"]
        await canned.provider.close(chat)
        return replies

    with canned_server(canned.said("Gone on."), keeps_open=True) as server:
        batches = [asyncio.run(batch(server.url)) for _ in "ab"]
    assert batches == [["Gone on."] * 2] * 2


@every_provider
async def test_a_request_can_show_the_tools_and_be_answered_in_words(canned: Canned) -> None:
    with canned_server(canned.said("Enough said.")) as server:
        async with interview_model(canned.provider, new_key(), base_url=server.url) as chat:
            shown = canned.provider.with_tools(chat, TOOLS)
            not_to_call = canned.provider.with_tools_not_to_call(chat, TOOLS)
            for model in (shown, not_to_call):
                assert (await model.ainvoke([HumanMessage("Go on.")])).text == "Enough said."

    first, second = (sent.body for sent in server.received)
    assert first["tools"] == second["tools"]  # so what is cached with them still holds
    assert first != second
