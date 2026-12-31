"""The run that makes one thing a person asked for, whatever it is, and writes how it ended.

Invariant: the making lasts no longer than it is given, once its provider's client is
loaded. Writing how it ended comes after, outside that time.

Invariant: before each request what was asked for and the key are looked for again
(``check_still_asked``). A run whose own row was ended for it, or went with its
person's data or with a job that they removed, sends nothing more, writes nothing, and
has not failed. One whose key was removed, replaced or refused sends nothing more on it,
and has failed.

Invariant: every way a run can end is written to its row, once: what it made, its
failure, or that shutdown cut it off. Only a process that dies, or a database that does
not take that write, leaves one unfinished (see ``job_board.model_runs.asking``). What
it made has been paid for, so a database that fails as it is kept is tried again
(``KEPT_AGAIN_AFTER``).

Invariant: no log line or stored failure quotes what was asked, what the model was sent
or a reply. An error's text may quote the request, so it is never logged.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field

from langchain_core.language_models import BaseChatModel
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as NoConnectionToSpare
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_key.saved_key import SavedKey, still_saved
from job_board.model_key.sealing import open_sealed
from job_board.model_runs.asking import Kind, end, is_unfinished
from job_board.model_runs.reading_failures import marking_a_failed_key, run_failure
from job_board.model_runs.run_errors import KeyGone
from job_board.providers.provider import Provider
from job_board.table_codes import RunFailure

logger = logging.getLogger(__name__)

# The seconds before each further try at keeping what a run made, for a database that is
# being restarted or whose every connection is taken.
KEPT_AGAIN_AFTER = (2, 5)
# How long all the tries may take together. The last can go on for ten seconds more, while
# the driver lets go of a statement whose database has fallen silent. That is 50 in all,
# inside the minute a run has past its time to write its end (``STALE_AFTER`` of each
# kind). Later than that, the person may already have asked, and paid, again. The 20
# seconds a shutdown waits for a run are enough only where the database refuses at once:
# with a slower one, the shutdown ends the run and what it made is lost.
KEPT_WITHIN_SECONDS = 40

# Only the tests give one: None in its place asks for the real model of the provider the
# key is of.
type ChatModelFactory = Callable[[str], AbstractAsyncContextManager[BaseChatModel]]


@dataclass(frozen=True)
class RunServices:
    """What the run of a question, or of a writing about a job, reaches the world through.

    An interview's runs have ``interview.runs.InterviewServices``.
    """

    sessionmaker: async_sessionmaker[AsyncSession] = field(repr=False)
    service_key: bytes = field(repr=False)  # opens the person's sealed key
    model_factory: ChatModelFactory | None = field(repr=False)


@dataclass(frozen=True)
class Taken:
    id: int
    person_id: int
    key: SavedKey


class NoLongerAsked(Exception):
    """What was asked for was ended for this run, or went with its person's data or with a job
    that they removed."""


def model_for(
    services: RunServices,
    taken: Taken,
    real: Callable[[Provider, str], AbstractAsyncContextManager[BaseChatModel]],
) -> AbstractAsyncContextManager[BaseChatModel]:
    """The key is unsealed here and kept nowhere but in the model. ``real`` opens the model
    as this kind of run asks it, by ``Provider.opened``.
    """
    provider = taken.key.provider
    key = open_sealed(
        taken.key.sealed, taken.person_id, provider.code, service_key=services.service_key
    )
    return real(provider, key) if services.model_factory is None else services.model_factory(key)


async def check_still_asked(services: RunServices, kind: Kind, taken: Taken) -> None:
    if not await is_unfinished(services.sessionmaker, kind, taken.id):
        raise NoLongerAsked
    async with services.sessionmaker() as session:
        if not await still_saved(session, taken.person_id, taken.key):
            raise KeyGone


async def _keep[Made](keep: Callable[[Made], Awaitable[object]], made: Made) -> None:
    """Keeps what was made, or raises why the last try could not, or that time ran out.

    A try whose answer was lost, or that was cut off, may have been kept all the same.
    The row has then ended, and neither the next try nor a failure changes it.
    """
    async with asyncio.timeout(KEPT_WITHIN_SECONDS):
        for wait in KEPT_AGAIN_AFTER:
            try:
                await keep(made)
                return
            except OperationalError, InterfaceError, NoConnectionToSpare:
                await asyncio.sleep(wait)
        await keep(made)


async def _run[Made](
    services: RunServices,
    kind: Kind,
    taken: Taken,
    seconds: float,
    make: Callable[[float], Awaitable[Made]],
    keep: Callable[[Made], Awaitable[object]],
) -> None:
    limit = asyncio.timeout(None)
    code: RunFailure
    try:
        async with (
            limit,
            marking_a_failed_key(services.sessionmaker, taken.person_id, taken.key),
        ):
            # In a thread and before the limit, as ``check_key`` does.
            await asyncio.to_thread(taken.key.provider.load_client)
            ends = asyncio.get_running_loop().time() + seconds
            limit.reschedule(ends)
            made = await make(ends)
        await _keep(keep, made)
        return
    except NoLongerAsked:
        return
    except Exception as error:
        code, reason = (
            ("timed-out", "timed-out")
            if limit.expired()
            else run_failure(taken.key.provider, error)
        )
    # Warned of only where the row was still there to fail. A run whose person deleted their
    # data meanwhile, or the job it is about, can end here too, with nothing to read or with
    # a model that failed.
    if await end(services.sessionmaker, kind, taken.id, failure=code):
        logger.warning("person %d: %s's run failed: %s", taken.person_id, kind.named, reason)


async def _cut_off(services: RunServices, kind: Kind, taken: Taken) -> None:
    if await end(services.sessionmaker, kind, taken.id, failure="interrupted"):
        logger.warning("person %d: %s's run was cut off by shutdown", taken.person_id, kind.named)


def _not_written(kind: Kind, taken: Taken, error: Exception) -> None:
    logger.warning(
        "person %d: could not write how %s ended: %s",
        taken.person_id,
        kind.named,
        type(error).__name__,
    )


async def carry_out[Made](
    services: RunServices,
    kind: Kind,
    taken: Taken,
    *,
    seconds: float,
    make: Callable[[float], Awaitable[Made]],
    keep: Callable[[Made], Awaitable[object]],
) -> None:
    """Raises only when cancelled.

    ``make`` is told when it must be over by, on the loop's clock, and has
    ``seconds`` until then. ``keep`` ends the row with what it made, only while the row is
    unfinished, since it may be called again.
    """
    try:
        await _run(services, kind, taken, seconds, make, keep)
    except asyncio.CancelledError:
        try:
            await _cut_off(services, kind, taken)
        except Exception as error:
            _not_written(kind, taken, error)
        raise
    except Exception as error:
        _not_written(kind, taken, error)
