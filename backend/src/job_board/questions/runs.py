"""The run that answers one question: the model reads with the tools until it answers.

Invariant: a run asks the model MODEL_CALLS times at most, and has RUN_SECONDS for that
once its provider's client is loaded. Its last request can call no tool, and is sent
when the calls run out or when less time is left than two replies may take, so that what
was paid for ends in an answer.

Invariant: before each request the question and the key are looked for again, and how a
run ends is written to the question, once (see ``job_board.model_runs.one_run``).

Invariant: no reply goes back to the model holding a tool call that got no result, which
OpenAI refuses (see ``job_board.providers.history``).

No log line or stored failure quotes the question, what the tools read, or a reply.
"""

import asyncio
from datetime import UTC, date, datetime
from functools import partial

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage

from job_board.model_runs.one_run import RunServices, carry_out, check_still_asked, model_for
from job_board.model_runs.run_errors import EmptyReply, ModelDeclined, ReplyCutOff
from job_board.model_runs.tool_calls import unread_calls
from job_board.providers.history import noted
from job_board.questions.answer import AnswerPart, answer_parts
from job_board.questions.asking import QUESTIONS, Asked, end_question
from job_board.questions.limits import MODEL_CALLS, RUN_SECONDS, call_seconds
from job_board.questions.model import question_model
from job_board.questions.prompt import answer_now, opening_message, system_message
from job_board.questions.tools import TOOLS, RunReading
from job_board.usage.counting import counted

# What the model hears of a call it has to make again.
NOT_WHOLE = (
    "Refused, and nothing read: the input was not whole JSON, so it is shown here as empty. "
    "Call the tool again with the whole input if the answer needs it."
)


def today_in_utc() -> date:
    """The service is not told where a person is, so the day of UTC stands for theirs."""
    return datetime.now(UTC).date()


async def _reply(
    services: RunServices,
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
    await check_still_asked(services, QUESTIONS, asked)
    provider = asked.key.provider
    with_tools = provider.with_tools_not_to_call if last else provider.with_tools
    so_far = provider.history(messages, asked.key.mark)
    request = [*so_far, answer_now()] if last else so_far
    async with counted(services.sessionmaker, asked.person_id, "questions", provider):
        reply = await with_tools(model, TOOLS).ainvoke(request)
    ending = provider.ending(reply)
    if ending == "cut-off":
        raise ReplyCutOff
    if ending == "declined":
        raise ModelDeclined
    return reply


async def _answer(services: RunServices, asked: Asked, ends: float) -> list[AnswerPart]:
    """The answer's parts, from a run that must be over at ``ends`` by the loop's clock."""
    async with model_for(services, asked, question_model) as model:
        return await _worked_out(services, asked, model, ends)


async def _worked_out(
    services: RunServices, asked: Asked, model: BaseChatModel, ends: float
) -> list[AnswerPart]:
    """What the model answers once it has read what it asked for."""
    provider = asked.key.provider
    read = RunReading(services.sessionmaker, asked.person_id)
    job = None
    if asked.about is not None:
        job = await read.job(asked.about)
        if job is None:  # rated no longer, and without it the question would be another one
            raise LookupError
    opening = opening_message(asked.question, job, today_in_utc())
    messages: list[BaseMessage] = [system_message(provider), opening]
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
        messages.append(noted(reply, asked.key.mark))
        messages += [await read.answer(call) for call in reply.tool_calls]
        messages += unread_calls(reply, NOT_WHOLE)


async def answer_question(services: RunServices, asked: Asked) -> None:
    """Answers the question and writes how it ended. It raises only when cancelled."""

    async def keep(answer: list[AnswerPart]) -> None:
        await end_question(services.sessionmaker, asked.id, answer=answer)

    await carry_out(
        services,
        QUESTIONS,
        asked,
        seconds=RUN_SECONDS,
        make=partial(_answer, services, asked),
        keep=keep,
    )
