"""The interview graph: the interviewer asks, the person answers, the tools save.

The graph is compiled once per application, with the saver, and each run
reaches it with its own context: the person's id, the run's id, the chat model
built on that person's key, the session maker, the model's provider, and the
key itself, still sealed. The context is never part of the state, so none of it
is saved with a step.

Invariant: within one interview, every request is the previous one with
messages added at the end (see ``prompt``), and the tool list never changes. Only
another saved key may change how the replies before it are sent: each goes as the
key's provider can read it, and stays saved as it was written.

Invariant: no database connection is held while the model answers. Each read
and write opens its own short session.

Invariant: before each request on a person's key the key is looked for again, and
nothing more is sent on one that was removed, replaced or refused.

Invariant: what a reply came to is counted, by ``usage.counting``, before
anything is done with it, so one that is kept from the conversation is counted
too.

Invariant: the ``ask`` node does nothing before it waits. When an answer
arrives, LangGraph runs the node again from its first line. It asks no model
either: a run adds the answer with this node alone, before it opens one.
"""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import takewhile
from typing import Annotated, Literal, TypedDict

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolCall, ToolMessage
from langchain_core.runnables import Runnable, RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.interview.claims import renew_claim
from job_board.interview.failures import (
    EmptyReply,
    KeyGone,
    LostClaim,
    ModelDeclined,
    ReplyCutOff,
    ReplyTimedOut,
)
from job_board.interview.model import reply_seconds
from job_board.interview.prompt import (
    ANSWER_UNREAD,
    LIMIT_REACHED,
    NO_FIRST_QUESTION,
    SAVED_SO_FAR,
    SAY_IT_AGAIN,
    answer_message,
    notice,
    opening_message,
    system_message,
)
from job_board.interview.tools import FINISH, TOOLS, finished, save, saved_section
from job_board.marks.passes import PassedOn
from job_board.model_key.saved_key import SavedKey, still_saved
from job_board.profiles import profile_of, stored_profile
from job_board.providers.history import noted
from job_board.providers.provider import Provider
from job_board.tool_calls import refused
from job_board.usage.counting import counted

# Model calls in one interview: nine sections, a question, a save and a
# correction or two each, with room to spare; past it, the interview stops.
INTERVIEW_MODEL_CALLS = 60
# Model calls between two answers: a save, a correction and the next question,
# with one to spare. More means the model is stuck on what it was told, or saves
# one section a reply.
ANSWER_MODEL_CALLS = 4

# What the model hears of a call that saved or ended nothing.
NOT_BEFORE_AN_ANSWER = "Nothing is saved before the person has answered. Ask first."
NOT_WHOLE = (
    "Refused, and nothing saved: the input was not whole JSON, so it is shown here as empty. "
    "Call the tool again with the whole input."
)
NOT_ENDED = "Not ended: a save in this reply was refused. Correct it, then end."

type Ended = Literal["finished", "stopped"]


class InterviewState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    resume_text: str  # the checked resume text when the interview started
    profile_shown: str  # the stored profile's JSON as the model last saw it
    model_calls: int
    calls_since_answer: int
    ended: Ended | None


@dataclass(frozen=True)
class Context:
    person_id: int
    run_id: str
    # None while an answer is saved, before anything that could fail opens a model.
    model: BaseChatModel | None = field(repr=False)
    sessionmaker: async_sessionmaker[AsyncSession] = field(repr=False)
    provider: Provider = field(repr=False)  # the model's
    # What the model asks on, or None for a key of the service's own, which nobody
    # saved: the evaluation's.
    key: SavedKey | None = field(default=None, repr=False)


async def profile_json(sessionmaker: async_sessionmaker[AsyncSession], person_id: int) -> str:
    """The person's profile as the profile route answers it, as JSON."""
    async with sessionmaker() as session:
        return (await profile_of(session, person_id)).model_dump_json()


def thread_config(thread_id: str) -> RunnableConfig:
    """The configuration naming the interview's thread, the key of its saved steps."""
    return {"configurable": {"thread_id": thread_id}}


def start_input(resume_text: str, shown: str, passes: Sequence[PassedOn] = ()) -> InterviewState:
    """A new interview's state: the opening message, holding the profile ``shown`` and passes."""
    return {
        "messages": [opening_message(shown, passes)],
        "resume_text": resume_text,
        "profile_shown": shown,
        "model_calls": 0,
        "calls_since_answer": 0,
        "ended": None,
    }


async def _renew_claim(context: Context) -> None:
    if not await renew_claim(context.sessionmaker, context.person_id, context.run_id):
        raise LostClaim


async def _look_for_the_key(context: Context) -> None:
    if context.key is None:
        return
    async with context.sessionmaker() as session:
        if not await still_saved(session, context.person_id, context.key):
            raise KeyGone


def _asked_with_the_tool_calls(messages: list[AnyMessage]) -> bool:
    """True when the last step ran tool calls whose reply also asked something."""
    if not isinstance(messages[-1], ToolMessage):
        return False
    calling = next(message for message in reversed(messages) if isinstance(message, AIMessage))
    return bool(calling.text.strip())


def _has_answered(messages: Sequence[AnyMessage]) -> bool:
    """Whether the person has said anything yet; the first message is the service's own."""
    return any(isinstance(message, HumanMessage) for message in messages[1:])


def _said_at_the_limit(messages: Sequence[AnyMessage]) -> InterviewState:
    """What ends the interview: the service's line, which owns up to an answer nobody read."""
    unread = isinstance(messages[-1], HumanMessage) and _has_answered(messages)
    return {
        "messages": [notice(ANSWER_UNREAD if unread else LIMIT_REACHED)],
        "ended": "stopped",
    }


def _said_after_too_many_calls(messages: Sequence[AnyMessage]) -> InterviewState:
    """What the interview waits on once the model has had all its calls for one answer.

    That is the last reply's own question where it asked one and every call beside
    it did as it was told. Otherwise it is a line of the service's, which says the
    answer was lost only when nothing of it was saved.
    """
    since = list(takewhile(lambda message: not isinstance(message, HumanMessage), messages[::-1]))
    at = next(place for place, message in enumerate(since) if isinstance(message, AIMessage))
    refusals = [
        each for each in since[:at] if isinstance(each, ToolMessage) and each.status == "error"
    ]
    if "?" in since[at].text and not refusals:
        return {}
    if any(isinstance(message, ToolMessage) and saved_section(message) for message in since):
        return {"messages": [notice(SAVED_SO_FAR)]}
    return {"messages": [notice(SAY_IT_AGAIN if _has_answered(messages) else NO_FIRST_QUESTION)]}


async def _whole_reply(
    asked: Runnable[LanguageModelInput, AIMessage], request: LanguageModelInput, seconds: float
) -> AIMessage:
    """The reply to ``request``, given up on once the whole of it has taken ``seconds``.

    The client's own limit holds for each wait, so a reply that comes in small
    pieces could outlast it, and outlast the claim: another run would then ask
    again, at the person's cost, while this one still waited.
    """
    try:
        async with asyncio.timeout(seconds):
            return await asked.ainvoke(request)
    except TimeoutError as error:
        raise ReplyTimedOut from error


async def _interviewer(state: InterviewState, runtime: Runtime[Context]) -> InterviewState:
    """The model's next reply, or the service's own line when a limit is reached.

    A reply cut off at the token limit, declined by the model, or holding
    nothing raises, and nothing of it is kept, so none of its tool calls runs:
    the run fails, and a retry asks again from the step before. The one empty
    reply kept from failing is one after tool calls whose reply asked a
    question: the model had nothing to add, so the interview waits on that
    question, with the empty reply counted as a call and kept out of the
    conversation.

    The interview's last call ends it there, unless its reply made tool calls,
    which run first. A question in that reply is not waited on, since no call
    would be left to read the answer.
    """
    context = runtime.context
    await _renew_claim(context)
    calls = state["model_calls"]
    if calls >= INTERVIEW_MODEL_CALLS:
        return _said_at_the_limit(state["messages"])
    if state["calls_since_answer"] >= ANSWER_MODEL_CALLS:
        return _said_after_too_many_calls(state["messages"])
    await _look_for_the_key(context)
    # Who wrote the replies so far may be another provider, or this one for another key.
    saved_key = "" if context.key is None else context.key.mark
    request = [
        system_message(context.provider, state["resume_text"]),
        *context.provider.history(state["messages"], saved_key),
    ]
    if context.model is None:
        raise RuntimeError("the run was given no model to ask")
    asked = context.provider.with_tools(context.model, TOOLS)
    async with counted(context.sessionmaker, context.person_id, "interview", context.provider):
        reply = await _whole_reply(asked, request, reply_seconds(context.provider))
    # Renewed again, so a run whose claim was taken while the model answered
    # keeps nothing of the reply and writes no step over the run that took it.
    await _renew_claim(context)
    ending = context.provider.ending(reply)
    if ending == "cut-off":
        raise ReplyCutOff
    if ending == "declined":
        raise ModelDeclined
    if not reply.tool_calls and not reply.text.strip():
        if not _asked_with_the_tool_calls(state["messages"]):
            raise EmptyReply
        kept: list[AnyMessage] = []
    else:
        kept = [noted(reply, saved_key)]
    update: InterviewState = {
        "messages": kept,
        "model_calls": calls + 1,
        "calls_since_answer": state["calls_since_answer"] + 1,
    }
    if calls + 1 >= INTERVIEW_MODEL_CALLS and not reply.tool_calls:
        update["messages"] = [*kept, notice(LIMIT_REACHED)]
        update["ended"] = "stopped"
    return update


def _after_interviewer(state: InterviewState) -> str:
    if state.get("ended") is not None:
        return END
    last = state["messages"][-1]
    return "tools" if isinstance(last, AIMessage) and last.tool_calls else "ask"


def _unread(reply: AIMessage) -> list[ToolMessage]:
    """An answer to each of the reply's calls whose input was not whole.

    ``providers.history`` shows such a call as one with an empty input. It is never
    run as one: some saves take an empty input, and would empty their section.
    """
    return [
        refused(ToolCall(name=call["name"], args={}, id=call["id"]), NOT_WHOLE)
        for call in reply.invalid_tool_calls
        if call["name"] is not None and call["id"] is not None
    ]


def _profile_after(shown: str, answers: Sequence[ToolMessage]) -> str:
    """The profile as the model knows it: what it was ``shown``, with each section saved since."""
    known = json.loads(shown)
    for answer in answers:
        section = saved_section(answer)
        if section is not None:
            known[section] = json.loads(answer.text)
    return stored_profile(known).model_dump_json()


async def _tools(state: InterviewState, runtime: Runtime[Context]) -> InterviewState:
    """Runs the reply's saves in order, answers every call, then ends the interview if asked to.

    Before the person's first answer it saves nothing: all the model has read by
    then is a resume, a profile and the titles and companies of jobs passed on,
    which are other people's words. That holds back an instruction in a title for
    the first reply alone, since the titles stay in the conversation.

    A reply that ends the interview says goodbye before it hears what became of
    its saves, so one with a refused call goes on instead, for the model to put
    it right.

    Run again, it repeats the same saves, which store the same sections. The
    claim is renewed first: a step run again by a run whose claim was taken
    over, or whose interview was removed, saves nothing.
    """
    context = runtime.context
    await _renew_claim(context)
    *before, last = state["messages"]
    if not isinstance(last, AIMessage):
        return {}
    answered = _has_answered(before)
    answers = [
        await save(call, context.person_id, context.sessionmaker)
        if answered
        else refused(call, NOT_BEFORE_AN_ANSWER)
        for call in last.tool_calls
        if call["name"] != FINISH
    ]
    answers += _unread(last)
    all_kept = all(answer.status == "success" for answer in answers)
    ending = [call for call in last.tool_calls if call["name"] == FINISH]
    answers += [finished(call) if all_kept else refused(call, NOT_ENDED) for call in ending]
    update: InterviewState = {
        "messages": list(answers),
        # The sections this step saved and no others, so that a change made by
        # hand while the model answered still goes with the next answer.
        "profile_shown": _profile_after(state["profile_shown"], answers),
    }
    if ending and all_kept:
        update["ended"] = "finished"
    return update


def _after_tools(state: InterviewState) -> str:
    return END if state.get("ended") == "finished" else "interviewer"


def _question(messages: list[AnyMessage]) -> str:
    return next(message.text for message in reversed(messages) if isinstance(message, AIMessage))


async def _ask(state: InterviewState, runtime: Runtime[Context]) -> InterviewState:
    """Waits for the person's answer to the last question, then adds it to the conversation.

    The stored profile goes with the answer when it differs from what the model
    last saw, which happens only after an edit by hand.
    """
    answer: str = interrupt(_question(state["messages"]))
    context = runtime.context
    shown = await profile_json(context.sessionmaker, context.person_id)
    changed = shown if shown != state["profile_shown"] else None
    return {
        "messages": [answer_message(answer, changed)],
        "profile_shown": shown,
        "calls_since_answer": 0,
    }


type InterviewGraph = CompiledStateGraph[InterviewState, Context, InterviewState, InterviewState]


def build_interview_graph(checkpointer: BaseCheckpointSaver[str]) -> InterviewGraph:
    builder = StateGraph(InterviewState, context_schema=Context)
    builder.add_node("interviewer", _interviewer)
    builder.add_node("tools", _tools)
    builder.add_node("ask", _ask)
    builder.add_edge(START, "interviewer")
    builder.add_conditional_edges("interviewer", _after_interviewer, ["tools", "ask", END])
    builder.add_conditional_edges("tools", _after_tools, ["interviewer", END])
    builder.add_edge("ask", "interviewer")
    return builder.compile(checkpointer=checkpointer)
