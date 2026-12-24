"""The run that answers one question: the model reads with the tools until it answers.

Invariant: a run asks the model MODEL_CALLS times at most and lasts no longer than
RUN_SECONDS once its provider's client is loaded. Its last request can call no tool, and
is sent when the calls run out or when less time is left than two replies may take, so
that what was paid for ends in an answer.

Invariant: before each request the question and the key are looked for again. A run
whose question was ended for it, or went with its person's data, sends nothing more,
writes nothing, and has not failed. One whose key was removed, replaced or refused
sends nothing more on it, and has failed.

Invariant: every way a run can end is written to the question, once: its answer, its
failure, or that shutdown cut it off. Only a process that dies leaves one unfinished
(see ``job_board.questions.asking``).

Invariant: no log line or stored failure quotes the question, what the tools read, or a
reply. A failure is logged by its code, or by its type's name when it is unexpected,
since an error's text may quote the request.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from functools import partial

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.interview.failures import (
    EmptyReply,
    InterviewFailure,
    KeyGone,
    ModelDeclined,
    ReplyCutOff,
)
from job_board.model_key.saved_key import still_saved
from job_board.model_key.sealing import open_sealed
from job_board.questions.answer import AnswerPart, answer_parts
from job_board.questions.asking import Asked, end_question, is_unfinished
from job_board.questions.limits import MODEL_CALLS, RUN_SECONDS, call_seconds
from job_board.questions.model import QuestionModelFactory, question_model
from job_board.questions.prompt import answer_now, opening_message, system_message
from job_board.questions.tools import TOOLS, Reading
from job_board.run_failures import marking_a_failed_key, run_failure
from job_board.usage.counting import counted

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QuestionServices:
    """What every run reaches the world through."""

    sessionmaker: async_sessionmaker[AsyncSession] = field(repr=False)
    service_key: bytes = field(repr=False)  # opens the person's sealed key
    model_factory: QuestionModelFactory | None = field(repr=False)


class _NoLongerAsked(Exception):
    """The question was ended for this run, or went with its person's data."""


async def _reply(
    services: QuestionServices,
    asked: Asked,
    model: BaseChatModel,
    messages: list[BaseMessage],
    *,
    last: bool,
) -> AIMessage:
    """One reply, counted. The last request asks for the answer and lets no tool be called.

    It keeps the tools and the instructions as they were, so that what the provider
    cached of them is read still.
    """
    if not await is_unfinished(services.sessionmaker, asked.id):
        raise _NoLongerAsked
    async with services.sessionmaker() as session:
        if not await still_saved(session, asked.person_id, asked.key):
            raise KeyGone
    provider = asked.key.provider
    with_tools = provider.with_tools_not_to_call if last else provider.with_tools
    request = [*messages, answer_now()] if last else messages
    async with counted(services.sessionmaker, asked.person_id, "questions", provider):
        reply = await with_tools(model, TOOLS).ainvoke(request)
    ending = provider.ending(reply)
    if ending == "cut-off":
        raise ReplyCutOff
    if ending == "declined":
        raise ModelDeclined
    return reply


async def _answer(services: QuestionServices, asked: Asked, ends: float) -> list[AnswerPart]:
    """The answer's parts, from a run that must be over at ``ends`` by the loop's clock."""
    provider = asked.key.provider
    key = open_sealed(
        asked.key.sealed, asked.person_id, provider.code, service_key=services.service_key
    )
    opening = (services.model_factory or partial(question_model, provider))(key)
    del key
    async with opening as model:
        return await _worked_out(services, asked, model, ends)


async def _worked_out(
    services: QuestionServices, asked: Asked, model: BaseChatModel, ends: float
) -> list[AnswerPart]:
    """What the model answers once it has read what it asked for."""
    provider = asked.key.provider
    read = Reading(services.sessionmaker, asked.person_id)
    job = None
    if asked.about is not None:
        job = await read.job(asked.about)
        if job is None:  # rated no longer, and without it the question would be another one
            raise LookupError
    messages: list[BaseMessage] = [system_message(provider), opening_message(asked.question, job)]
    calls = 0
    while True:
        calls += 1
        time_left = ends - asyncio.get_running_loop().time()
        last = calls == MODEL_CALLS or time_left < 2 * call_seconds(provider)
        reply = await _reply(services, asked, model, messages, last=last)
        if last or not reply.tool_calls:
            parts = answer_parts(reply.text, read.given)
            if not parts:
                raise EmptyReply
            return parts
        messages.append(reply)
        messages += [await read.answer(call) for call in reply.tool_calls]


async def _run(services: QuestionServices, asked: Asked) -> None:
    limit = asyncio.timeout(None)
    code: InterviewFailure
    try:
        async with (
            limit,
            marking_a_failed_key(services.sessionmaker, asked.person_id, asked.key),
        ):
            # In a thread, since the event loop has everybody else's requests to answer
            # meanwhile, and before the limit, which is for what the question takes.
            await asyncio.to_thread(asked.key.provider.load_client)
            ends = asyncio.get_running_loop().time() + RUN_SECONDS
            limit.reschedule(ends)
            answer = await _answer(services, asked, ends)
        await end_question(services.sessionmaker, asked.id, answer=answer)
        return
    except _NoLongerAsked:
        return
    except Exception as error:
        code, reason = (
            ("timed-out", "timed-out")
            if limit.expired()
            else run_failure(asked.key.provider, error)
        )
    # Said only of a question that was still there to fail: a deletion can show as a
    # tool with nothing to read, or as the model failing on its own account meanwhile.
    if await end_question(services.sessionmaker, asked.id, failure=code):
        logger.warning("person %d: a question's run failed: %s", asked.person_id, reason)


async def _cut_off(services: QuestionServices, asked: Asked) -> None:
    """Writes that shutdown ended the question, unless something else had."""
    if await end_question(services.sessionmaker, asked.id, failure="interrupted"):
        logger.warning("person %d: a question's run was cut off by shutdown", asked.person_id)


def _not_written(asked: Asked, error: Exception) -> None:
    """Says that the question was left unfinished, which reads as interrupted in time."""
    logger.warning(
        "person %d: could not write how a question ended: %s", asked.person_id, type(error).__name__
    )


async def answer_question(services: QuestionServices, asked: Asked) -> None:
    """Answers the question and writes how it ended. It raises only when cancelled."""
    try:
        await _run(services, asked)
    except asyncio.CancelledError:
        try:
            await _cut_off(services, asked)
        except Exception as error:
            _not_written(asked, error)
        raise
    except Exception as error:
        _not_written(asked, error)
