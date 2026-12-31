"""Reading and writing the documents that a person keeps beside a job.

Invariant: every write takes the person's row first, so two at once run one after the other, and
no job and no person holds more than the limits here.

They are found by their job, as a note is, and stay in reach once nothing else makes the job the
person's (``job_board.job_notes.keeping``).
"""

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_notes.document import Document, DocumentToWrite
from job_board.models import JobDocument
from job_board.person_row import take_turn
from job_board.postings.duplicates import documents_of_job, is_theirs_to_act_on, job_key_of
from job_board.table_codes import DOCUMENT_KINDS

# Judgements, each past what a real search needs.
MOST_ON_A_JOB = 20  # on all its boards together; one request reads them all
MOST_OF_A_PERSON = 1_000


class NoSuchJob(Exception):
    """The job is not the person's to act on, and they keep no document beside it."""


class NoSuchDocument(Exception):
    """The person keeps no such document beside this job."""


class TooManyOnTheJob(Exception):
    """The job holds all the documents it can, so nothing was added."""


class TooManyInAll(Exception):
    """The person keeps all the documents they can, so nothing was added."""


def _beside(person_id: int, posting_id: int) -> ColumnElement[bool]:
    """Whether a document is one of this person's beside this job."""
    on_the_job = documents_of_job(person_id, job_key_of(person_id, posting_id)).correlate(None)
    return JobDocument.id.in_(on_the_job)


async def _how_many(session: AsyncSession, which: ColumnElement[bool]) -> int:
    """Counted in the database, since a job's documents can hold a million characters."""
    return await session.scalar(select(func.count()).where(which)) or 0


async def _must_be_theirs(
    session: AsyncSession, person_id: int, posting_id: int, beside: int
) -> None:
    """Refuse a job that is not the person's and has none of their documents beside it."""
    if not beside and not await is_theirs_to_act_on(session, person_id, posting_id):
        raise NoSuchJob


async def _the_one(
    session: AsyncSession, person_id: int, posting_id: int, document_id: int
) -> JobDocument:
    found: JobDocument | None = await session.scalar(
        select(JobDocument).where(_beside(person_id, posting_id), JobDocument.id == document_id)
    )
    if found is None:
        raise NoSuchDocument
    return found


def _in_order(document: JobDocument) -> tuple[int, int, int]:
    """By kind, then the latest written first, with those of no day last."""
    day = document.written_on
    return (
        DOCUMENT_KINDS.index(document.kind),
        -day.toordinal() if day else 0,
        -document.id,
    )


async def documents_on_job(
    session: AsyncSession, person_id: int, posting_id: int
) -> list[Document]:
    found = await session.scalars(select(JobDocument).where(_beside(person_id, posting_id)))
    there = sorted(found, key=_in_order)
    await _must_be_theirs(session, person_id, posting_id, len(there))
    return [Document.model_validate(one) for one in there]


async def add_document(
    session: AsyncSession, person_id: int, posting_id: int, to_write: DocumentToWrite
) -> Document:
    """This commits."""
    await take_turn(session, person_id)
    there = await _how_many(session, _beside(person_id, posting_id))
    await _must_be_theirs(session, person_id, posting_id, there)
    if there >= MOST_ON_A_JOB:
        raise TooManyOnTheJob
    if await _how_many(session, JobDocument.person_id == person_id) >= MOST_OF_A_PERSON:
        raise TooManyInAll
    added = JobDocument(person_id=person_id, posting_id=posting_id, **to_write.model_dump())
    session.add(added)
    await session.commit()
    return Document.model_validate(added)


async def replace_document(
    session: AsyncSession,
    person_id: int,
    posting_id: int,
    document_id: int,
    to_write: DocumentToWrite,
) -> Document:
    """Put this in the place of all that the document says. Commits."""
    await take_turn(session, person_id)
    there = await _the_one(session, person_id, posting_id, document_id)
    for name, said in to_write.model_dump().items():
        setattr(there, name, said)
    await session.commit()
    return Document.model_validate(there)


async def remove_document(
    session: AsyncSession, person_id: int, posting_id: int, document_id: int
) -> None:
    """This commits."""
    await take_turn(session, person_id)
    await session.delete(await _the_one(session, person_id, posting_id, document_id))
    await session.commit()
