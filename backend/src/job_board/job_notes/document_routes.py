"""``/leads/{posting_id}/documents``: what the signed-in person keeps beside a job as documents.

Invariant: a person reads and writes their own alone, on what is theirs to act on. A posting that
is not there, one never rated for them and a job that another person added all answer the same
404. So do a document that is not there, one beside another job and another person's.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_notes import document_keeping
from job_board.job_notes.document import Document, DocumentToWrite
from job_board.job_notes.document_keeping import (
    MOST_OF_A_PERSON,
    MOST_ON_A_JOB,
    NoSuchDocument,
    NoSuchJob,
    TooManyInAll,
    TooManyOnTheJob,
)
from job_board.models import LARGEST_BIGINT, Person
from job_board.web.posting_id import PostingId
from job_board.web.recognized_refusals import (
    NO_SUCH_DOCUMENT,
    NO_SUCH_LEAD,
    DocumentNotThere,
    LeadNotThere,
)
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person

TOO_MANY_ON_THE_JOB = (
    f"This job has {MOST_ON_A_JOB} documents, the most it can hold. Remove one to add another."
)
TOO_MANY_IN_ALL = (
    f"You keep {MOST_OF_A_PERSON:,} documents, the most there is room for. Remove one, beside any "
    "job, to add another."
)

DocumentId = Annotated[int, Path(ge=1, le=LARGEST_BIGINT)]

NO_LEAD: dict[int | str, dict[str, Any]] = {
    **SIGN_IN_REQUIRED,
    404: {"model": LeadNotThere, "description": "No such lead"},
}
NO_DOCUMENT: dict[int | str, dict[str, Any]] = {
    **SIGN_IN_REQUIRED,
    404: {"model": DocumentNotThere, "description": "No such document beside this job"},
}

router = APIRouter(prefix="/leads/{posting_id}/documents")


@contextmanager
def _answering_not_found() -> Iterator[None]:
    try:
        yield
    except NoSuchJob:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_LEAD) from None
    except NoSuchDocument:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_DOCUMENT) from None


@router.get("", responses=NO_LEAD)
async def read_documents(
    posting_id: PostingId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[Document]:
    """Every document that the person keeps beside a job, on whichever board's posting: by kind,
    and then the latest written first.
    """
    with _answering_not_found():
        return await document_keeping.documents_on_job(session, person.id, posting_id)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        **NO_LEAD,
        409: {"model": Refused, "description": "The job, or the person, has all it can hold"},
    },
)
async def add_document(
    posting_id: PostingId,
    to_write: DocumentToWrite,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Document:
    """Keep a document beside a job. Every part is sent, null for one that there is none of."""
    with _answering_not_found():
        try:
            return await document_keeping.add_document(session, person.id, posting_id, to_write)
        except TooManyOnTheJob:
            raise HTTPException(status.HTTP_409_CONFLICT, TOO_MANY_ON_THE_JOB) from None
        except TooManyInAll:
            raise HTTPException(status.HTTP_409_CONFLICT, TOO_MANY_IN_ALL) from None


@router.put("/{document_id}", responses=NO_DOCUMENT)
async def replace_document(
    posting_id: PostingId,
    document_id: DocumentId,
    to_write: DocumentToWrite,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Document:
    """Put this in the place of all that one document says."""
    with _answering_not_found():
        return await document_keeping.replace_document(
            session, person.id, posting_id, document_id, to_write
        )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NO_DOCUMENT)
async def remove_document(
    posting_id: PostingId,
    document_id: DocumentId,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Remove one document from beside a job."""
    with _answering_not_found():
        await document_keeping.remove_document(session, person.id, posting_id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
