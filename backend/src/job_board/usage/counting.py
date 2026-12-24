"""Counting what a request on a person's own model key came to, as tokens of four kinds.

Every request to a model on a person's key is made inside ``counted``, which
gathers what the replies report of themselves and adds it to the person's row
for the day, the purpose and the model.

Invariant: a reply that reports its tokens is counted whatever becomes of it: cut
off, declined, unreadable, empty, or dropped because its caller had lost the
right to keep it. It was paid for. So the count is written as the block ends,
before anything its caller does next, and whether or not the block raised. A
request that failed reports nothing, and writes nothing.

Invariant: counting changes nothing for its caller. A count that cannot be
written is given up after WRITE_SECONDS with one warning, naming only the kind of
the failure since an error's text may quote what was sent. A person whose data
was deleted meanwhile is not even that: there is nobody left to count for.

Invariant: each token is in one kind alone. LangChain reports the input with the
tokens read from the cache and written to it inside it, and those two beside it,
so both are taken away from it here, and nowhere else.

Between a reply and its count a stopping service cancels the caller. The count is
finished first, and the caller is cancelled then. What is lost is a request whose
reply never came, though it may have been paid for, and the count of a process
killed outright in that moment.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.tracers.context import register_configure_hook
from sqlalchemy import Date, cast, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.late_writes import person_is_gone
from job_board.models import ModelUsage
from job_board.usage.purposes import Purpose

logger = logging.getLogger(__name__)

# The longest a count holds its caller up. Its one short statement takes
# milliseconds; this is for a database that hangs. An interview's turn cut off by
# shutdown waits it out too, inside the 5 seconds that render.yaml leaves over.
WRITE_SECONDS = 3.0
# The day a request is counted on, by the database's clock: one clock for the web
# service and the scheduled functions, and one day for people in every place.
TODAY = cast(func.timezone("UTC", func.now()), Date)
# A reply that says how long each write is kept leaves the first of these at zero
# and gives the others; one that does not gives the first alone.
_CACHE_WRITES = ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")


class _Gathered(BaseCallbackHandler):
    """What the replies in one block report, as LangChain hands each one over.

    It is told of a reply as soon as there is one, before anything reads it, so
    one that turns out to be unreadable is here too.
    """

    run_inline = True  # on the event loop, so a reply is here before its caller has it

    def __init__(self) -> None:
        self.calls = 0
        self.input_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0
        self.output_tokens = 0

    @property
    def ignore_chat_model(self) -> bool:
        return True  # told of a request, LangChain would write its whole prompt out for this

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generation in (one for several in response.generations for one in several):
            if isinstance(generation, ChatGeneration) and isinstance(generation.message, AIMessage):
                usage = generation.message.usage_metadata
                if usage is not None:
                    self._add(usage)

    def _add(self, usage: UsageMetadata) -> None:
        details: dict[str, Any] = {**usage.get("input_token_details", {})}
        read = details.get("cache_read", 0)
        written = sum(details.get(kind, 0) for kind in _CACHE_WRITES)
        self.calls += 1
        self.input_tokens += usage["input_tokens"] - read - written
        self.cache_read_tokens += read
        self.cache_write_tokens += written
        self.output_tokens += usage["output_tokens"]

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
    sessionmaker: async_sessionmaker[AsyncSession], person_id: int, purpose: Purpose, model: str
) -> AsyncIterator[None]:
    """Counts what the replies to the requests made inside the block came to.

    ``model`` is the name the code asks for, which is the one the prices know.
    """
    gathered = _Gathered()
    token = _GATHERING.set(gathered)
    try:
        yield
    finally:
        _GATHERING.reset(token)
        if gathered.calls:
            await _to_its_end(_write(sessionmaker, person_id, purpose, model, gathered.counts()))


async def _to_its_end(write: Coroutine[Any, Any, None]) -> None:
    """Awaits the write, and finishes it before letting a cancellation of the caller through."""
    writing = asyncio.create_task(write)
    try:
        await asyncio.shield(writing)
    except asyncio.CancelledError:
        await writing
        raise


async def _write(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    purpose: Purpose,
    model: str,
    counts: dict[str, int],
) -> None:
    try:
        async with asyncio.timeout(WRITE_SECONDS), sessionmaker() as session, session.begin():
            await _add_to_the_day(session, person_id, purpose, model, counts)
    except Exception as error:
        if isinstance(error, IntegrityError) and person_is_gone(error):
            return
        logger.warning(
            "person %d: could not count what a request for %s came to: %s",
            person_id,
            purpose,
            type(error).__name__,
        )


async def _add_to_the_day(
    session: AsyncSession, person_id: int, purpose: Purpose, model: str, counts: dict[str, int]
) -> None:
    """Adds to what is there in one statement, so requests that end together all count."""
    row = insert(ModelUsage).values(
        person_id=person_id, day=TODAY, purpose=purpose, model=model, **counts
    )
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
