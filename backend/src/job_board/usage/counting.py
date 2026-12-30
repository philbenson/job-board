"""Counting what a request on a person's own model key came to, as tokens of four kinds.

Invariant: a reply that reports its tokens is counted whatever becomes of it: cut
off, declined, unreadable, empty, or dropped because its caller had lost the
right to keep it. It was paid for. So the count is written as the block of
``counted`` ends, whether or not the block raised.

What the person is shown can still be too low. A reply that the client itself could not
read may have been paid for, but the client hands over none of it, its tokens included.
So may a request whose reply never came, and a process killed between a reply and its
count loses that count.

Invariant: counting changes nothing for its caller. A count that is not written
in WRITE_SECONDS is given up, and one that cannot be is a warning, naming only the
kind of the failure since an error's text may quote what was sent. A person whose data
was deleted meanwhile is not even warned of. A caller cancelled between a reply and its
count is cancelled once the count is finished or given up.

Invariant: each token is in one kind alone. What a reply reports as its input or
its output holds other kinds for some providers and not for others, so the
provider's module reads the report.
"""

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.tracers.context import register_configure_hook
from sqlalchemy import Date, cast, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.models import ModelUsage
from job_board.person_row import says_person_is_gone
from job_board.providers.provider import Provider, TokenCounts
from job_board.table_codes import Purpose

logger = logging.getLogger(__name__)

# The longest a count holds its caller up. A rating waits it out inside the margin of
# time_for_one_rating in scoring/batch.py, and any run of the web service that shutdown
# cuts off waits it out too, as the sum in render.yaml says.
WRITE_SECONDS = 3.0
# The day a request is counted on, by the database's clock: one clock for the web
# service and the scheduled functions, and one day for people in every place.
TODAY = cast(func.timezone("UTC", func.now()), Date)
# What a provider adds to a model's name to say which version of it answered: a day, a number.
_MAKING = re.compile(r"-[0-9][0-9-]*")
_LOOKS_LIKE_A_NAME = re.compile(r"[A-Za-z0-9._:/-]{1,80}")
# Held here so that none is collected before it ends.
_given_up: set[asyncio.Task[Exception | None]] = set()


class _Gathered(BaseCallbackHandler):
    """LangChain hands a reply over before anything reads it, so one that turns out to be
    unreadable is here too.
    """

    run_inline = True  # on the event loop, so a reply is here before its caller has it

    def __init__(self, provider: Provider) -> None:
        self._provider = provider
        self.calls = 0
        self.input_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0
        self.output_tokens = 0

    @property
    def ignore_chat_model(self) -> bool:
        return True  # or LangChain would write out the whole prompt, to tell this of a request

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generation in (one for several in response.generations for one in several):
            if isinstance(generation, ChatGeneration) and isinstance(generation.message, AIMessage):
                self._tell_of_another_model(generation.message)
                usage = generation.message.usage_metadata
                if usage is not None:
                    self._add(self._provider.token_counts(usage))

    def _tell_of_another_model(self, reply: AIMessage) -> None:
        """A provider can answer for a model it has retired with another, at another price, and
        say so nowhere else.
        """
        asked, named = self._provider.model, reply.response_metadata.get("model_name")
        if named is None or named == asked:
            return
        if not isinstance(named, str) or not _LOOKS_LIKE_A_NAME.fullmatch(named):
            named = "something that is no name"
        elif named.startswith(asked) and _MAKING.fullmatch(named.removeprefix(asked)):
            return
        logger.warning("%s answered for %s with %s", self._provider.name, asked, named)

    def _add(self, tokens: TokenCounts) -> None:
        self.calls += 1
        self.input_tokens += tokens.input
        self.cache_read_tokens += tokens.cache_read
        self.cache_write_tokens += tokens.cache_write
        self.output_tokens += tokens.output

    def counts(self) -> dict[str, int]:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "output_tokens": self.output_tokens,
        }


# Registered once, here: LangChain keeps every variable it is given for good, and
# its own ready-made counter gives it a new one at each use.
_GATHERING: ContextVar[_Gathered | None] = ContextVar("gathering_usage", default=None)
register_configure_hook(_GATHERING, inheritable=True)  # so it reaches a model inside a graph


@asynccontextmanager
async def counted(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    purpose: Purpose,
    provider: Provider,
) -> AsyncIterator[None]:
    """Counts what the replies to the requests made inside the block came to. Every request
    to a model on a person's key is made inside one.

    The count is kept under the name the code asks for its model by, which is the one its
    prices know.
    """
    gathered = _Gathered(provider)
    token = _GATHERING.set(gathered)
    try:
        yield
    finally:
        _GATHERING.reset(token)
        if gathered.calls:
            write = _add_to_the_day(
                sessionmaker, person_id, purpose, provider.model, gathered.counts()
            )
            await _in_time(write, person_id, purpose)


async def _in_time(write: Coroutine[Any, Any, None], person_id: int, purpose: Purpose) -> None:
    """Awaits the write for WRITE_SECONDS at most, and warns if it may not have been made.

    One given up while the database was committing it may count all the same.
    """
    loop = asyncio.get_running_loop()
    limit = loop.time() + WRITE_SECONDS
    writing = asyncio.create_task(_failure_in(write))
    try:
        await asyncio.wait({writing}, timeout=WRITE_SECONDS)
    except asyncio.CancelledError:
        await asyncio.wait({writing}, timeout=limit - loop.time())
        raise
    finally:
        failure = _failure_of(writing)
        if failure is not None and not (
            isinstance(failure, IntegrityError) and says_person_is_gone(failure)
        ):
            logger.warning(
                "person %d: what a request for %s came to may be missing from the counts: %s",
                person_id,
                purpose,
                type(failure).__name__,
            )


async def _failure_in(write: Coroutine[Any, Any, None]) -> Exception | None:
    """Never raises: from a write that was given up, that would reach nobody but asyncio,
    which logs a failure with its text.
    """
    try:
        await write
    except Exception as failure:
        return failure
    return None


def _failure_of(writing: asyncio.Task[Exception | None]) -> BaseException | None:
    """Gives up a write that has not ended.

    The caller does not wait for it to stop: under a database that has fallen silent, the
    driver goes on trying to end the statement for 10 seconds more. An event loop that
    closes does wait.
    """
    if not writing.done():
        # Cancelled while its statement is out, it never goes on to commit.
        writing.cancel()
        _given_up.add(writing)
        writing.add_done_callback(_given_up.discard)
        return TimeoutError()
    return asyncio.CancelledError() if writing.cancelled() else writing.result()


async def _add_to_the_day(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    purpose: Purpose,
    model: str,
    counts: dict[str, int],
) -> None:
    """Adds to what is there in one statement, so requests that end together all count."""
    row = insert(ModelUsage).values(
        person_id=person_id, day=TODAY, purpose=purpose, model=model, **counts
    )
    async with sessionmaker() as session, session.begin():
        await session.execute(
            row.on_conflict_do_update(
                index_elements=[
                    ModelUsage.person_id,
                    ModelUsage.day,
                    ModelUsage.purpose,
                    ModelUsage.model,
                ],
                set_={name: getattr(ModelUsage, name) + row.excluded[name] for name in counts},
            )
        )
