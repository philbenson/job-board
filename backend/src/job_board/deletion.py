"""``DELETE /me``: remove everything the service keeps of the signed-in person.

The resume's file goes first, since it is the one thing the database cannot take
with it. Then the person's row goes, and every other row of theirs with it, by
foreign keys that cascade. Which boards their links named is written down in the
same transaction, without the person, for the fetcher.

Invariant: once this has answered 204, no row and no file of the person's is
left, but for the cases below. Nothing is held in the database while the
store deletes the file, so an upload can land meanwhile. So the resume's row is
read before the file goes and again with the person locked, and if it is no
longer the same row the file goes again. Past that lock no upload can write its
row: it waits for this to end, is refused by its foreign key, and takes its own
file back.

Work of theirs under way can hold rows this must delete while it waits for one
this already has: the interview saver's pruning deletes from its tables in the
reverse of the order the cascade does. PostgreSQL then ends one of the two with
a deadlock. When that is this one nothing is lost, and it starts over.

What can still outlive a person is the file of an upload under way at that very
moment. If the store does not answer when that upload asks it to take the file
back, one line in the log, at error level, names the person's id, and whoever
runs the service removes ``resumes/<id>.pdf`` by hand. Nothing says so in three
rarer cases: the service is stopped between that upload's file and its row; the
store keeps a file without answering for it after the file is deleted here and
before the row is; or an upload was cut off before its row on an earlier day,
and no store is set up any more. That last person is answered 204 all the same:
nothing tells them from anyone else with no resume, and to refuse all of those
would leave a service that never had a store unable to delete anybody. Nobody
reaches such a file through the service: the person comes back under a new id,
and no id is used twice.

One thing outlives the rows, in the service's memory alone: the times of the
person's key checks in the last hour (see ``model_key/check_limits.py``).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from psycopg.errors import DeadlockDetected
from sqlalchemy import delete, func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.models import LeftBoard, PastedLink, Person, ResumeRow
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person
from job_board.resumes.routes import object_key
from job_board.resumes.store import ResumeStore, StoreDidNotAnswer

# How often this starts from the file again, because the resume changed meanwhile
# or on a deadlock. A person uploads by hand and has one interview, which prunes
# once a run, so a second time is already rare.
TRIES = 3

# None of these says the resume is still stored: the store may have dropped it.
DID_NOT_ANSWER = (
    "Your data is not deleted yet: resume storage did not answer. Try again, and that finishes it"
)
NOT_SET_UP = (
    "Your data is not deleted: resume storage is not set up, so your resume's file "
    "cannot be reached"
)
KEPT_CHANGING = (
    "Your data is not deleted yet: it kept changing meanwhile. Try again, and that finishes it"
)

router = APIRouter()


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        503: {
            "model": Refused,
            "description": "Not deleted yet: resume storage did not answer or is not set up, "
            "or the data kept changing",
        },
    },
)
async def delete_my_data(
    request: Request,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Deletes everything kept of the signed-in person, their resume's file included.

    A person with nothing kept is answered alike, so asking twice is safe. Their
    sign-in is not touched, and their next request starts again from nothing.
    """
    person_id = person.id  # a rollback below would have the row read again
    store: ResumeStore | None = request.app.state.resume_store
    for _ in range(TRIES):
        uploaded_at = await session.scalar(
            select(ResumeRow.uploaded_at).where(ResumeRow.person_id == person_id)
        )
        await session.commit()  # hold nothing open while the store answers
        if store is not None:
            try:
                # Even with no row: an upload cut off before its row leaves a file.
                await store.delete(object_key(person_id))
            except StoreDidNotAnswer:
                raise _not_deleted(DID_NOT_ANSWER) from None
        elif uploaded_at is not None:
            raise _not_deleted(NOT_SET_UP)
        try:
            if await _remove_person(session, person_id, uploaded_at):
                return Response(status_code=status.HTTP_204_NO_CONTENT)
        except OperationalError as error:
            # The one refusal of its kind that can happen here: a serialization
            # failure needs a stricter isolation level than the engine's, and
            # no lock here is waited for with a limit.
            if not isinstance(error.orig, DeadlockDetected):
                raise
            await session.rollback()
    raise _not_deleted(KEPT_CHANGING)


def _not_deleted(why: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=why)


async def _remove_person(
    session: AsyncSession, person_id: int, uploaded_at: datetime | None
) -> bool:
    """Remove the person and every row of theirs, unless their resume is not the one read before.

    ``uploaded_at`` is what the resume's row said before its file was deleted,
    or None when there was no row. Commits, or gives the locks back.
    """
    there = await session.scalar(select(Person.id).where(Person.id == person_id).with_for_update())
    if there is None:  # another request of theirs deleted it all first
        await session.rollback()
        return True
    # A first upload holds the person's row until it commits, so the lock above
    # has waited for it. One that replaces a resume holds only the resume's row,
    # so this read asks for that row's lock and waits for it here.
    uploaded_since = await session.scalar(
        select(ResumeRow.uploaded_at).where(ResumeRow.person_id == person_id).with_for_update()
    )
    if uploaded_since != uploaded_at:
        await session.rollback()
        return False
    await _keep_the_boards(session, person_id)
    await session.execute(delete(Person).where(Person.id == person_id))
    await session.commit()
    return True


async def _keep_the_boards(session: AsyncSession, person_id: int) -> None:
    """Write down each board the person's links name, so that the fetcher can still close it.

    Each stands for their links to it as if the live ones were removed now, and
    keeps when the last of them went: a reading since then is what shows that the
    settings name the board too. A board that someone else's live link names is
    written as well. That link keeps it open for as long as it lives, and two
    people who delete at once each see the other's.

    Only the day is kept, as the midnight in UTC that ends it. The moment itself
    would be the same for all of a person's boards and for nobody else's, and so
    would tell which boards were one person's. The day's start would be too
    early: a reading under way as they leave late in the evening can start more
    than a day after it, which is how the fetcher knows a board of the settings.
    """
    last_went = func.max(func.coalesce(PastedLink.removed_at, func.now()))
    named = (
        select(
            PastedLink.source,
            PastedLink.board,
            # A day, not 24 hours, would be an hour off where the database's
            # own time zone changes its clocks.
            func.date_trunc("day", last_went, "UTC") + literal_column("interval '24 hours'"),
        )
        .where(PastedLink.person_id == person_id)
        .group_by(PastedLink.source, PastedLink.board)
        # In one order, so that two deletions never wait for each other's rows.
        .order_by(PastedLink.source, PastedLink.board)
    )
    kept = insert(LeftBoard).from_select(["source", "board", "left_at"], named)
    await session.execute(
        kept.on_conflict_do_update(
            index_elements=[LeftBoard.source, LeftBoard.board],
            set_={"left_at": func.greatest(LeftBoard.left_at, kept.excluded.left_at)},
        )
    )
