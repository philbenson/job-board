"""The interview's runs: each a task of the service's own, holding the interview's claim.

Invariant: every run ends with its claim released, recording why it failed
when it did, or abandoned to staleness when the process dies. A run that lost
its claim, to another run or with an interview that was deleted, releases
nothing: it never writes over the other run's claim, and it has not failed.

Invariant: a run that finished or failed leaves its thread one saved step,
the last, pruned while it still holds the claim, so each later request reads
the conversation once rather than once per step. A run cut off by shutdown or
taken over leaves its steps, and the next run to end prunes them.

A turn finishes on the key it started with, even one removed or replaced while
it ran: the person started it, it asks the model ANSWER_MODEL_CALLS times at
most, and the next turn opens the key saved by then, or refuses without one.

Invariant: no log line, recorded failure or answer quotes the resume, an
answer, the profile or a reply. A failure is logged by its code, or by its
type's name when it is unexpected, since an error's text may quote the request.
"""

import asyncio
import logging
from collections.abc import Coroutine
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.interview.claims import release_claim, renew_claim
from job_board.interview.failures import (
    INTERVIEW_FAILURES,
    EmptyReply,
    InterviewFailure,
    LostClaim,
    ModelDeclined,
    ReplyCutOff,
)
from job_board.interview.graph import Context, InterviewGraph, InterviewState, thread_config
from job_board.interview.model import InterviewModelFactory, interview_model
from job_board.model_errors import failure_reason, mark_key_failure
from job_board.model_key.saved_key import SavedKey
from job_board.model_key.sealing import SealBroken, SealedUnderAnotherKey, open_sealed
from job_board.providers.provider import Provider

logger = logging.getLogger(__name__)

# How long shutdown waits for the runs in flight before it cancels them: enough
# for most model calls to come back and their step to be saved. A run still
# going then is cut off, recorded as interrupted and retried by the person,
# rather than killed by the host while it holds its claim. The grace runs after
# uvicorn's 30-second wait for requests (Dockerfile) and before the saver's
# connections close, 5 seconds at most: 55 for the three. A run cut off just as its
# reply came counts it first, for 3 more at most (WRITE_SECONDS in
# usage/counting.py), and the 58 must stay under maxShutdownDelaySeconds in
# render.yaml, 60.
SHUTDOWN_GRACE_SECONDS = 20.0


@dataclass(frozen=True)
class RunServices:
    """What every run reaches the world through."""

    graph: InterviewGraph = field(repr=False)
    saver: BaseCheckpointSaver[str] = field(repr=False)  # the graph's own, to prune its steps
    sessionmaker: async_sessionmaker[AsyncSession] = field(repr=False)
    service_key: bytes = field(repr=False)  # opens the person's sealed key
    model_factory: InterviewModelFactory | None = field(repr=False)


@dataclass(frozen=True)
class Turn:
    """One run of one person's interview, holding the claim ``run_id``."""

    person_id: int
    run_id: str
    thread_id: str
    key: SavedKey
    # The start's input, the person's answer, or None to go on from the last saved step.
    graph_input: InterviewState | Command[str] | None = field(repr=False)


class InterviewRuns:
    """The runs this process has started and not yet seen end, one registry per application."""

    def __init__(self, *, grace_seconds: float = SHUTDOWN_GRACE_SECONDS) -> None:
        self._grace_seconds = grace_seconds
        # Held here so a running task is never collected before it ends.
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, run: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(run)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def settle(self) -> None:
        """Waits for every run started so far to end."""
        if self._tasks:
            await asyncio.wait(set(self._tasks))

    async def stop(self) -> None:
        """Waits out the grace, then cancels every run still going and waits for them to end."""
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=self._grace_seconds)
        pending = set(self._tasks)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def _stored(reason: str) -> InterviewFailure:
    """The interview's code for a reason ``failure_reason`` gives, without its details.

    A spending limit, one the person set or the monthly one of their usage tier,
    is ``no-credit`` too, and the page's sentence for it names all three: each way
    their account will pay for no more just now. Only the key differs, left
    unmarked because a limit lifts by itself.
    """
    if reason == "spend-limit":
        return "no-credit"
    if reason.startswith("refused-"):
        return "refused"
    for code in INTERVIEW_FAILURES:
        if reason == code:
            return code
    return "unexpected"


def _failure(provider: Provider, error: Exception) -> tuple[InterviewFailure, str]:
    """The interview's code for what ended a run, and the reason the log gives."""
    code: InterviewFailure
    match error:
        case SealedUnderAnotherKey():
            code = "not-sealed-here"
        case SealBroken():
            code = "unopenable"
        case ReplyCutOff() | ModelDeclined() | EmptyReply():
            code = error.code
        case _ if isinstance(error, provider.errors()):
            reason, _ = failure_reason(provider, error)
            return _stored(reason), reason
        case _:
            return "unexpected", f"unexpected: {type(error).__name__}"
    return code, code


def _lost_its_claim(turn: Turn) -> None:
    logger.warning(
        "person %d: the interview's run lost its claim and stopped: "
        "another run took it over, or the interview was deleted",
        turn.person_id,
    )


async def _has_lost_its_claim(services: RunServices, turn: Turn) -> bool:
    """Whether the claim is known to be gone; False when the database will not say."""
    try:
        return not await renew_claim(services.sessionmaker, turn.person_id, turn.run_id)
    except Exception:
        return False  # the failure that led here is the one to record


async def _converse(services: RunServices, turn: Turn) -> None:
    provider = turn.key.provider
    # In a thread: the first turn with a provider waits for its client to load, and
    # the event loop has everybody else's requests to answer meanwhile.
    await asyncio.to_thread(provider.load_client)
    key = open_sealed(
        turn.key.sealed, turn.person_id, provider.code, service_key=services.service_key
    )
    model = (services.model_factory or partial(interview_model, provider))(key)
    del key
    context = Context(turn.person_id, turn.run_id, model, services.sessionmaker, provider)
    try:
        await services.graph.ainvoke(
            turn.graph_input, thread_config(turn.thread_id), context=context
        )
    except provider.errors() as error:
        _, key_failure = failure_reason(provider, error)
        if key_failure is not None:
            await mark_key_failure(services.sessionmaker, turn.person_id, turn.key, key_failure)
        raise


async def _run(services: RunServices, turn: Turn) -> InterviewFailure | None:
    """Runs the graph. Gives the code of the failure that ended it, logged, or None.

    Whatever fails, the claim is asked for before it is called a failure. Every
    row of an interview goes with it and with its person, so between two
    renewals a deletion can show as a write the database refuses, or go unseen
    while the model fails on its own account.
    """
    try:
        await _converse(services, turn)
        return None
    except LostClaim:
        raise
    except Exception as error:
        code, reason = _failure(turn.key.provider, error)
    if await _has_lost_its_claim(services, turn):
        raise LostClaim
    logger.warning("person %d: the interview's run failed: %s", turn.person_id, reason)
    return code


async def _prune(services: RunServices, turn: Turn) -> None:
    """Drops every step of the thread but the last, keeping that step's pending pause.

    A failure is logged and changes nothing else: the steps stay, and the next
    run to end prunes them.
    """
    try:
        # Renewed first, so the prune runs only while this run holds the claim
        # and never under a run that took it over.
        if await renew_claim(services.sessionmaker, turn.person_id, turn.run_id):
            await services.saver.aprune([turn.thread_id], strategy="keep_latest")
    except Exception as error:
        if await _has_lost_its_claim(services, turn):
            _lost_its_claim(turn)  # a deletion met it in the same rows
            return
        logger.warning(
            "person %d: could not prune the interview's steps: %s",
            turn.person_id,
            type(error).__name__,
        )


async def run_interview(services: RunServices, turn: Turn) -> None:
    """Runs the interview until it waits, ends or fails, prunes, then releases the claim.

    It raises only when cancelled, after recording the run as interrupted.
    """
    failure: InterviewFailure | None = None
    ended = False  # finished or failed, rather than cut off or stopped by a lost claim
    try:
        failure = await _run(services, turn)
        ended = True
    except LostClaim:
        _lost_its_claim(turn)
    except asyncio.CancelledError:
        failure = "interrupted"
        logger.warning("person %d: the interview's run was cut off by shutdown", turn.person_id)
        raise
    finally:
        try:
            if ended:
                await _prune(services, turn)
        finally:  # a shutdown that cuts the prune off still releases, keeping the outcome
            try:
                await release_claim(services.sessionmaker, turn.person_id, turn.run_id, failure)
            except Exception as error:  # the claim goes stale, and the next run takes it over
                logger.warning(
                    "person %d: could not release the interview's claim: %s",
                    turn.person_id,
                    type(error).__name__,
                )
