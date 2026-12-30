"""The claim a run holds on an interview: the statements that take it again, renew it and
release it. A start takes it as it makes the row (``start_interview`` in ``routes.py``).

Invariant: one run at a time per person. A run holds the interview while its row names the
run's id, and renews the claim around each model call and before each tool step. So a claim
older than ``STALE_AFTER`` belongs to a run that stopped without releasing it, and the next
run may take it over. The run that lost it, or whose interview was deleted while it ran,
finds out at its next renewal and stops, saving nothing more.
"""

from datetime import timedelta

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.models import Checkpoint, InterviewRow
from job_board.table_codes import RunFailure

# Longer than the limit on a whole reply, which the graph sets, and a tool step's few
# statements together, the most a live run goes between two renewals.
STALE_AFTER = timedelta(minutes=10)


def live_claim() -> ColumnElement[bool]:
    return and_(
        InterviewRow.run_id.is_not(None), InterviewRow.running_since > func.now() - STALE_AFTER
    )


def unclaimed() -> ColumnElement[bool]:
    # Not the negation of live_claim: with no claim the comparison is null, and a negated null
    # matches no row.
    return or_(
        InterviewRow.run_id.is_(None), InterviewRow.running_since <= func.now() - STALE_AFTER
    )


def _last_step() -> ColumnElement[str | None]:
    return (
        select(Checkpoint.checkpoint_id)
        .where(Checkpoint.thread_id == InterviewRow.thread_id, Checkpoint.checkpoint_ns == "")
        .order_by(Checkpoint.checkpoint_id.desc())
        .limit(1)
        .scalar_subquery()
    )


async def claim(session: AsyncSession, person_id: int, run_id: str, seen_step: str | None) -> bool:
    """Gives the interview to ``run_id`` unless a live run holds it, clearing the last failure.

    ``seen_step`` is the id of the last saved step the caller read, None when it read none.
    The claim is taken only while that step is still the last: were a turn to run and end
    between the caller's read and its claim, an answer meant for one question would resume
    the next. The caller commits.
    """
    claimed = await session.scalar(
        update(InterviewRow)
        .where(
            InterviewRow.person_id == person_id,
            unclaimed(),
            _last_step().is_not_distinct_from(seen_step),
        )
        .values(run_id=run_id, running_since=func.now(), failure=None)
        .returning(InterviewRow.person_id)
    )
    return claimed is not None


async def renew_claim(
    sessionmaker: async_sessionmaker[AsyncSession], person_id: int, run_id: str
) -> bool:
    """False when another run has the claim, or the interview is gone."""
    async with sessionmaker() as session, session.begin():
        renewed = await session.scalar(
            update(InterviewRow)
            .where(InterviewRow.person_id == person_id, InterviewRow.run_id == run_id)
            .values(running_since=func.now())
            .returning(InterviewRow.person_id)
        )
    return renewed is not None


async def release_claim(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    run_id: str,
    failure: RunFailure | None,
) -> None:
    """Ends ``run_id``'s claim, recording ``failure``. A run that lost it records nothing."""
    async with sessionmaker() as session, session.begin():
        await session.execute(
            update(InterviewRow)
            .where(InterviewRow.person_id == person_id, InterviewRow.run_id == run_id)
            .values(run_id=None, running_since=None, failure=failure)
        )
