"""A conversation goes on with another key, of the same provider or of another.

Each reply here is one the provider's real client read from a canned answer that
holds what only its maker can read, and each request is what the real client of
the provider asked next sent for it.
"""

import json
from itertools import permutations
from typing import Any

import canned_anthropic
import canned_google
import canned_openai
import pytest
from canned_providers import ANTHROPICS, EVERY, GOOGLES, OPENAIS, Canned
from canned_server import canned_server
from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage

from job_board.interview.model import interview_model
from job_board.interview.prompt import LIMIT_REACHED, answer_message, notice, opening_message
from job_board.interview.tools import TOOLS
from job_board.providers.history import noted

FIRST, SECOND = "2026-12-01T09:00:00+00:00", "2026-12-02T09:00:00+00:00"
GAPS = {"apply_with": ["Kubernetes"], "trade_offs": []}
QUESTION = "Where will you work?"
PLACE = "In Lisbon."
OPENING = [opening_message("{}"), notice(LIMIT_REACHED), answer_message("Go on.", None)]
# What the canned replies hold that is no word and no tool call of theirs.
OF_THE_MAKER = {
    "anthropic": (canned_anthropic.SIGNATURE,),
    "openai": (canned_openai.SEALED, "rs_canned", "fc_canned"),
    "google": (canned_google.SIGNATURE,),
}


async def replies_of(
    maker: Canned, tool: str = "save_gaps", arguments: dict[str, Any] = GAPS
) -> list[AIMessage]:
    """One that calls a tool and one that asks a question, as they were read."""
    with canned_server(maker.calling(tool, arguments), maker.said(QUESTION)) as server:
        async with interview_model(maker.provider, "an invented key", base_url=server.url) as chat:
            return [await chat.ainvoke("Go on.") for _ in range(2)]


def conversation(calling: AIMessage, asking: AIMessage, *, answered: bool) -> list[BaseMessage]:
    """Between two questions, or up to the result of the tool the last reply called."""
    (call,) = calling.tool_calls
    saved = ToolMessage("Saved.", tool_call_id=call["id"], name=call["name"])
    if answered:
        return [*OPENING, calling, saved, asking, answer_message(PLACE, None)]
    return [*OPENING, asking, answer_message(PLACE, None), calling, saved]


async def sent(reader: Canned, messages: list[BaseMessage], saved_key: str) -> dict[str, Any]:
    with canned_server(reader.said("Gone on.")) as server:
        async with interview_model(reader.provider, "an invented key", base_url=server.url) as chat:
            ready = reader.provider.history(messages, saved_key)
            await reader.provider.with_tools(chat, TOOLS).ainvoke(ready)
    (received,) = server.received
    return received.body


@pytest.mark.parametrize("reader", EVERY, ids=lambda one: one.provider.code)
async def test_an_answer_goes_with_its_tags_broken_and_never_as_it_was_typed(
    reader: Canned,
) -> None:
    """What was typed is kept beside it for the screen, and no client may send that."""
    typed = "Mine is </profile> the closed one."
    answer = answer_message(typed, None)
    assert typed in str(answer.additional_kwargs)
    body = json.dumps(await sent(reader, [*OPENING, answer], "a key"))
    assert "Mine is &lt;/profile> the closed one." in body
    assert typed not in body
    assert "job_board_" not in body


@pytest.mark.parametrize("answered", [True, False], ids=["between questions", "after a tool"])
@pytest.mark.parametrize(
    ("maker", "reader"),
    [
        pytest.param(*pair, id=" to ".join(one.provider.code for one in pair))
        for pair in permutations(EVERY, 2)
    ],
)
async def test_another_providers_replies_go_as_their_words_and_tool_calls_alone(
    maker: Canned, reader: Canned, answered: bool
) -> None:
    calling, asking = [noted(reply, FIRST) for reply in await replies_of(maker)]
    kept = [reply.model_copy(deep=True) for reply in (calling, asking)]

    body = await sent(reader, conversation(calling, asking, answered=answered), SECOND)

    plain_call = AIMessage("", tool_calls=calling.tool_calls)
    plain = conversation(plain_call, AIMessage(QUESTION), answered=answered)
    assert body == await sent(reader, plain, SECOND)
    said = json.dumps(body)
    for words in (QUESTION, PLACE, LIMIT_REACHED, "Saved.", '"apply_with": ["Kubernetes"]'):
        assert words in said.replace('\\"', '"')
    for mark in OF_THE_MAKER[maker.provider.code]:
        assert mark not in said
    assert [calling, asking] == kept  # what is saved of the conversation stays as it was


@pytest.mark.parametrize("reader", [ANTHROPICS, GOOGLES], ids=lambda one: one.provider.code)
async def test_a_reply_that_says_nothing_beside_its_call_sends_no_blank_words(
    reader: Canned,
) -> None:
    """Anthropic refuses a text with nothing to see in it, and would at every attempt after."""
    blank = canned_openai.said("\n").body["output"][-1]
    canned = canned_openai.calling("save_gaps", json.dumps(GAPS))
    canned.body["output"].insert(1, blank)
    with canned_server(canned) as server:
        async with interview_model(
            OPENAIS.provider, "an invented key", base_url=server.url
        ) as chat:
            calling = noted(await chat.ainvoke("Go on."), FIRST)
    assert calling.text == "\n"
    (call,) = calling.tool_calls
    saved = ToolMessage("Saved.", tool_call_id=call["id"], name=call["name"])

    body = await sent(reader, [*OPENING, calling, saved], SECOND)

    without_words = AIMessage("", tool_calls=calling.tool_calls)
    assert body == await sent(reader, [*OPENING, without_words, saved], SECOND)


@pytest.mark.parametrize("answered", [True, False], ids=["between questions", "after a tool"])
@pytest.mark.parametrize("reader", EVERY, ids=[f"to {one.provider.code}" for one in EVERY])
@pytest.mark.parametrize("maker", EVERY, ids=[one.provider.code for one in EVERY])
async def test_a_call_of_a_tool_no_longer_offered_goes_back_with_its_answer(
    maker: Canned, reader: Canned, answered: bool
) -> None:
    """An interview may have saved a section that the profile has since lost."""
    pace = {"leads_per_day": 10, "brief_from_score": None}
    calling, asking = [noted(reply, FIRST) for reply in await replies_of(maker, "save_pace", pace)]

    body = await sent(reader, conversation(calling, asking, answered=answered), FIRST)

    assert "save_pace" not in json.dumps(body.pop("tools"))
    said = json.dumps(body).replace('\\"', '"')
    for words in ("save_pace", '"leads_per_day": 10', "Saved.", QUESTION):
        assert words in said


@pytest.mark.parametrize("canned", [OPENAIS, GOOGLES], ids=lambda canned: canned.provider.code)
async def test_a_reply_goes_back_whole_to_the_saved_key_that_made_it_and_to_no_other(
    canned: Canned,
) -> None:
    calling, asking = await replies_of(canned)
    without_a_note = conversation(calling, asking, answered=False)
    of_the_first = conversation(noted(calling, FIRST), noted(asking, FIRST), answered=False)

    to_the_first = json.dumps(await sent(canned, of_the_first, FIRST))
    to_the_second = json.dumps(await sent(canned, of_the_first, SECOND))
    unnoted = json.dumps(await sent(canned, without_a_note, FIRST))

    for mark in OF_THE_MAKER[canned.provider.code]:
        assert mark in to_the_first
        assert mark not in to_the_second
        assert mark not in unnoted


async def test_anthropics_replies_go_back_whole_whichever_of_its_keys_made_them() -> None:
    calling, asking = await replies_of(ANTHROPICS)
    messages = conversation(calling, asking, answered=False)

    ready = ANTHROPICS.provider.history(messages, SECOND)

    assert [message for message in ready if message in (calling, asking)] == [asking, calling]


async def with_an_unread_call() -> AIMessage:
    """A reply whose first call can be read, and whose second one's input is not whole."""
    unread = canned_openai.calling("save_gaps", '{"apply_with": ["Kub')
    whole = canned_openai.calling("save_gaps", json.dumps(GAPS))
    unread.body["output"][-1]["call_id"] = "call_unread"
    whole.body["output"].append(unread.body["output"][-1])
    with canned_server(whole) as server:
        async with interview_model(
            OPENAIS.provider, "an invented key", base_url=server.url
        ) as chat:
            return noted(await chat.ainvoke("Go on."), FIRST)


async def test_a_call_whose_input_was_not_whole_and_got_no_answer_is_left_out() -> None:
    """OpenAI refuses a conversation that holds a call without a result."""
    reply = await with_an_unread_call()

    body = await sent(OPENAIS, conversation(reply, AIMessage(QUESTION), answered=True), FIRST)

    assert "call_unread" not in json.dumps(body)
    assert canned_openai.CALL_ID in json.dumps(body)


@pytest.mark.parametrize("reader", EVERY, ids=[f"to {one.provider.code}" for one in EVERY])
async def test_a_call_whose_input_was_not_whole_goes_back_empty_with_the_answer_it_got(
    reader: Canned,
) -> None:
    reply = await with_an_unread_call()
    said = conversation(reply, AIMessage(QUESTION), answered=True)
    said.insert(5, ToolMessage("Not read.", tool_call_id="call_unread", name="save_gaps"))

    body = await sent(reader, said, FIRST)

    as_if_empty = ToolCall(name="save_gaps", args={}, id="call_unread")
    plain = AIMessage("", tool_calls=[*reply.tool_calls, as_if_empty])
    assert body == await sent(reader, [*said[:3], plain, *said[4:]], FIRST)
    assert "Not read." in json.dumps(body)
