"""What a model writes about a lead and keeps with it: the statements each kind shares.

Invariant: a person has one document of a kind about a job, the last one finished, and
it is read, replaced and thrown away on whichever board's posting of the job is named
(``job_board.duplicates``). Finishing the next empties the one before it, in the same
transaction, and one that fails leaves it standing. Two jobs that an edit makes one may
have two until the next is finished: the later one is read.

Invariant: the day's limit counts all that were asked for. So one thrown away keeps its
row, empty, and an empty row goes only as another is asked for, once it is a day old.

Invariant: only a document the person has been shown is thrown away. So it is named by its
number, which rises from one asked for to the next, and a later one is left as it is.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.duplicates import writings_of_job
from job_board.marks.saving import take_turn
from job_board.model_runs.asking import A_DAY, Kind, ended_in
from job_board.model_runs.run_errors import InterviewFailure
from job_board.models import LeadWriting, Posting
from job_board.writing_kinds import WritingKind


@dataclass(frozen=True, eq=False)
class Writing(Kind):
    """One kind of ``lead_writings``, whose rows ``code`` names."""

    table: type[LeadWriting] = field(default=LeadWriting, init=False)
    code: WritingKind

    def of(self, person_id: int) -> ColumnElement[bool]:
        return and_(super().of(person_id), LeadWriting.kind == self.code)

    def about(self, person_id: int, posting_id: int) -> ColumnElement[bool]:
        """Whether a row is one of the kind, this person's, on the posting's job on any board."""
        job_key = select(Posting.job_key).where(Posting.id == posting_id).scalar_subquery()
        on_the_job = writings_of_job(person_id, job_key).correlate(None)
        return and_(self.of(person_id), LeadWriting.id.in_(on_the_job))


@dataclass(frozen=True)
class Document:
    """What was written, and of what."""

    id: int
    posting_id: int  # the posting it was written from, of all its job's
    asked_at: datetime
    content: dict[str, Any]


@dataclass(frozen=True)
class WritingProgress:
    """What a person has of one kind about one job."""

    document: Document | None
    running: bool  # whether another is being written
    failure: InterviewFailure | None  # why the last one asked for was not written
    last_asked: int | None  # the last one's number, or None when no row says one was asked for


async def write_down(session: AsyncSession, kind: Writing, person_id: int, posting_id: int) -> int:
    """The id of a new one's row, in the transaction in which its turn was taken."""
    await session.execute(
        delete(LeadWriting).where(
            kind.of(person_id),
            LeadWriting.document.is_(None),
            LeadWriting.asked_at <= func.now() - A_DAY,
        )
    )
    row = (
        insert(LeadWriting)
        .values(person_id=person_id, posting_id=posting_id, kind=kind.code)
        .returning(LeadWriting.id)
    )
    return (await session.execute(row)).scalar_one()


async def finish(
    sessionmaker: async_sessionmaker[AsyncSession],
    kind: Writing,
    writing_id: int,
    person_id: int,
    posting_id: int,
    content: dict[str, Any],
) -> bool:
    """Ends one with what was written, in the place of the one before it.

    False, with nothing changed, when it had ended already or went with its person.

    The person's row is taken first. A deletion of their data holds it and comes to the
    earlier document before this one, the other way round from here: without that row
    PostgreSQL would have to end one of the two.
    """
    async with sessionmaker() as session, session.begin():
        await take_turn(session, person_id)
        if not await ended_in(session, kind, writing_id, document=content):
            return False
        await session.execute(
            update(LeadWriting)
            .where(kind.about(person_id, posting_id), LeadWriting.id != writing_id)
            .values(document=None)
        )
    return True


def _last_written(
    about: ColumnElement[bool],
) -> Select[tuple[int, int, datetime, dict[str, Any] | None]]:
    """The document that is read of a job, of those it has."""
    return (
        select(LeadWriting.id, LeadWriting.posting_id, LeadWriting.asked_at, LeadWriting.document)
        .where(about, LeadWriting.document.is_not(None))
        .order_by(LeadWriting.id.desc())
        .limit(1)
    )


async def held(
    session: AsyncSession, kind: Writing, person_id: int, posting_id: int
) -> Document | None:
    """The document that stands about the posting's job, held until the transaction ends.

    Whatever would change it, empty it or put another in its place waits until then. None
    when there is none, and when another took its place while this waited for it.
    """
    last = _last_written(kind.about(person_id, posting_id)).with_for_update()
    found = (await session.execute(last)).one_or_none()
    return None if found is None else Document(*found)


async def rewrite(session: AsyncSession, document: Document, content: dict[str, Any]) -> None:
    """Puts this in the place of what is in the document, which ``held`` gave."""
    await session.execute(
        update(LeadWriting).where(LeadWriting.id == document.id).values(document=content)
    )


async def progress_of(
    session: AsyncSession, kind: Writing, person_id: int, posting_id: int
) -> WritingProgress:
    """What the person has of the kind about the posting's job."""
    about = kind.about(person_id, posting_id)
    # The last one first: read after the document, a run that ended in between would show
    # as over with nothing written, and whoever was waiting for it would stop.
    last = (
        await session.execute(
            select(
                LeadWriting.id,
                LeadWriting.finished_at.is_(None).label("unfinished"),
                LeadWriting.failure,
                kind.died().label("died"),
            )
            .where(about)
            .order_by(LeadWriting.id.desc())
            .limit(1)
        )
    ).one_or_none()
    if last is None:
        return WritingProgress(None, running=False, failure=None, last_asked=None)
    written = (await session.execute(_last_written(about))).one_or_none()
    return WritingProgress(
        None if written is None else Document(*written),
        running=last.unfinished and not last.died,
        failure="interrupted" if last.died else last.failure,
        last_asked=last.id,
    )


async def throw_away(
    session: AsyncSession, kind: Writing, person_id: int, posting_id: int, writing_id: int
) -> bool:
    """Empties the one named, and any before it; False, with nothing changed, if a later stands.

    True too when there was nothing to do: none stands, or the number is above the one that
    does. The number is compared with the person's own about the posting's job alone, so
    the answer says nothing of whose another number is.

    Why the next was not written goes too, or it would be said again of nothing at the next
    read. One being written goes on, and is kept when it is finished. Whoever calls commits.
    """
    about = kind.about(person_id, posting_id)
    written = LeadWriting.document.is_not(None)
    stands = await session.scalar(select(func.max(LeadWriting.id)).where(about, written))
    if stands is None or stands != writing_id:
        return stands is None or stands < writing_id
    # By number, so that one finished since the look above is left standing.
    named = and_(written, LeadWriting.id <= writing_id)
    await session.execute(
        update(LeadWriting)
        .where(about, or_(named, LeadWriting.failure.is_not(None), kind.died()))
        .values(
            document=None,
            failure=None,
            finished_at=func.coalesce(LeadWriting.finished_at, func.now()),
        )
    )
    return True
