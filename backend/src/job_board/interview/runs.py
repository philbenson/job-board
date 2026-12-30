"""The interview's runs: each a task of the service's own, holding the interview's claim.

Invariant: every run ends with its claim released, recording why it failed
when it did, or left to go stale when the process dies or the release itself
fails. A run that lost its claim, to another run or with an interview that was
deleted, releases nothing: it never writes over the other run's claim, and it
has not failed.

Invariant: a run that finished or failed leaves its thread one saved step,
the last, pruned while it still holds the claim, so each later request reads
the conversation once rather than once per step. A run cut off by shutdown or
taken over leaves its steps, as does one whose pruning fails, and the next run
to end prunes them.

A turn asks on the key it started with and on no other. Once that key is
removed, replaced or refused it sends nothing more and has failed, and a retry
goes on from the last saved step on the key saved by then, or refuses without one.

Invariant: no log line or recorded failure quotes the resume, an answer, the
profile or a reply. A failure is logged by its code, or by its type's name when
it is unexpected, since an error's text may quote the request.
"""

import asyncio
import logging
from dataclasses import dataclass, field, replace
from functools import partial

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.interview.claims import release_claim, renew_claim
from job_board.interview.graph import Context, InterviewGraph, InterviewState, thread_config
from job_board.interview.model import interview_model
from job_board.model_key.saved_key import SavedKey
from job_board.model_key.sealing import open_sealed
from job_board.model_runs.one_run import ChatModelFactory
from job_board.model_runs.reading_failures import marking_a_failed_key, run_failure
from job_board.model_runs.run_errors import EmptyReply, LostClaim, ModelDeclined, ReplyCutOff
from job_board.table_codes import InterviewFailure

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InterviewServices:
    """What an interview's runs reach the world through.

    The runs of a question, a brief and a resume have ``model_runs.one_run.RunServices``.
    """

    graph: InterviewGraph = field(repr=False)
    saver: BaseCheckpointSaver[str] = field(repr=False)  # the graph's own, to prune its steps
    sessionmaker: async_sessionmaker[AsyncSession] = field(repr=False)
    service_key: bytes = field(repr=False)  # opens the person's sealed key
    model_factory: ChatModelFactory | None = field(repr=False)


@dataclass(frozen=True)
class Turn:
    """One run of one person's interview, holding the claim ``run_id``."""

    person_id: int
    run_id: str
    thread_id: str
    key: SavedKey
    # The start's input, the person's answer, or None to go on from the last saved step.
    graph_input: InterviewState | Command[str] | None = field(repr=False)


def _lost_its_claim(turn: Turn) -> None:
    logger.warning(
        "person %d: the interview's run lost its claim and stopped: "
        "another run took it over, or the interview was deleted",
        turn.person_id,
    )


async def _has_lost_its_claim(services: InterviewServices, turn: Turn) -> bool:
    """Whether the claim is known to be gone; False when the database will not say."""
    try:
        return not await renew_claim(services.sessionmaker, turn.person_id, turn.run_id)
    except Exception:
        return False  # the failure that led here is the one to record


async def _converse(services: InterviewServices, turn: Turn) -> None:
    """Runs the graph until it waits or ends.

    An answer is saved first, by the ``ask`` step alone, before anything that can
    fail for a reason of its own: the client, the sealed key, the model. The page
    has let go of the words by now, so a run that failed without them would lose
    them, and a retry goes on from the last saved step.
    """
    provider = turn.key.provider
    config = thread_config(turn.thread_id)
    context = Context(turn.person_id, turn.run_id, None, services.sessionmaker, provider, turn.key)
    graph_input = turn.graph_input
    if isinstance(graph_input, Command):
        await services.graph.ainvoke(graph_input, config, context=context, interrupt_after=["ask"])
        graph_input = None
    # In a thread: the first turn with a provider waits for its client to load, and
    # the event loop has everybody else's requests to answer meanwhile.
    await asyncio.to_thread(provider.load_client)
    key = open_sealed(
        turn.key.sealed, turn.person_id, provider.code, service_key=services.service_key
    )
    opening = (services.model_factory or partial(interview_model, provider))(key)
    del key
    async with (
        marking_a_failed_key(services.sessionmaker, turn.person_id, turn.key),
        opening as model,
    ):
        await services.graph.ainvoke(graph_input, config, context=replace(context, model=model))


async def _count_unkept(services: InterviewServices, turn: Turn) -> None:
    """Counts a reply that was paid for and could not be kept, in the interview's own count.

    The failed step keeps nothing, so without this neither the page nor the limit
    on an interview would know of it, however often it was tried again. It is
    written as though by the ``ask`` step, after which the interviewer comes next
    as before. A failure to write is logged and changes nothing else.
    """
    config = thread_config(turn.thread_id)
    try:
        calls = (await services.graph.aget_state(config)).values["model_calls"]
        await services.graph.aupdate_state(config, {"model_calls": calls + 1}, as_node="ask")
    except Exception as error:
        logger.warning(
            "person %d: could not count a reply: %s", turn.person_id, type(error).__name__
        )


async def _run(services: InterviewServices, turn: Turn) -> InterviewFailure | None:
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
        code, reason = run_failure(turn.key.provider, error)
        unkept = isinstance(error, ReplyCutOff | ModelDeclined | EmptyReply)
    if await _has_lost_its_claim(services, turn):
        raise LostClaim
    logger.warning("person %d: the interview's run failed: %s", turn.person_id, reason)
    if unkept:
        await _count_unkept(services, turn)
    return code


async def _prune(services: InterviewServices, turn: Turn) -> None:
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


async def run_interview(services: InterviewServices, turn: Turn) -> None:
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
