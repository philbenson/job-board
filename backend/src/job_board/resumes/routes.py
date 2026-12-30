"""``/resume``: upload, read and remove the signed-in person's one resume.

The file is read once, as it is uploaded, and is not kept: what stays is its
text, with the file's size and when it was uploaded. Each upload replaces the
row before it whole, with the person's check cleared, so the text is always that
of the file the row describes.

Few files are in memory at once: an upload takes one of a few places before a
byte of its file is read, and gives it back once the text is read; see
``ResumeTextReader.place``.

Invariant: no database transaction or connection is held while the file arrives
or its text is read, so a slow upload or reading never ties up the pool. The
sign-in's work is committed before the body is read. The reading runs in a child
process the server only waits on, so it never blocks the server; see
``text_reading``.

The upload is the raw PDF as the request body, so no byte of it is read until
the sign-in has been checked; see ``upload``.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Person, ResumeRow
from job_board.resumes.text_reading import ReadingBusy, ResumeTextReader
from job_board.resumes.text_rules import MAX_RESUME_BYTES, MAX_RESUME_PAGES, Reading
from job_board.resumes.upload import LONGEST_ARRIVAL_SECONDS, read_pdf
from job_board.web.recognized_refusals import READING_BUSY, ResumeReadingBusy
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person
from job_board.web.writes_after_deletion import DATA_DELETED

router = APIRouter()


class SavedResume(BaseModel):
    size_bytes: int
    uploaded_at: datetime


class Resume(BaseModel):
    """The signed-in person's resume, or null before their first upload."""

    resume: SavedResume | None


@router.get("/resume", responses=SIGN_IN_REQUIRED)
async def read_resume(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Resume:
    row = await session.scalar(select(ResumeRow).where(ResumeRow.person_id == person.id))
    if row is None:
        return Resume(resume=None)
    return Resume(resume=SavedResume(size_bytes=row.size_bytes, uploaded_at=row.uploaded_at))


@router.put(
    "/resume",
    responses={
        **SIGN_IN_REQUIRED,
        400: {"model": Refused, "description": "The file ended before its declared length"},
        409: {"model": Refused, "description": DATA_DELETED},
        408: {"model": Refused, "description": "The file took too long to arrive"},
        411: {"model": Refused, "description": "No declared length"},
        413: {"model": Refused, "description": "Over 5 MB, or longer than declared"},
        415: {"model": Refused, "description": "Not sent as a PDF, or not a PDF"},
        503: {"model": ResumeReadingBusy, "description": "Reading resumes is busy"},
    },
    # The body is read by the route itself, so it is described here.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/pdf": {
                    # In bytes, as a length is where the format is binary.
                    "schema": {"type": "string", "format": "binary", "maxLength": MAX_RESUME_BYTES}
                }
            },
            "x-longest-arrival-seconds": LONGEST_ARRIVAL_SECONDS,
            "x-most-pages-read": MAX_RESUME_PAGES,
        }
    },
)
async def upload_resume(
    request: Request,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Resume:
    """Keeps the text of the PDF in the body as the signed-in person's resume.

    It replaces any before it. The file itself is not kept.
    """
    person_id = person.id
    await session.commit()  # hold nothing open while the file arrives and its text is read
    reader: ResumeTextReader = request.app.state.resume_text_reader
    read: tuple[Reading, int] | None
    try:
        read = await _read_once(request, reader, person_id)
    except ReadingBusy:
        read = None
    if read is None:
        # Raised out here because the refusal holds the frames it came through,
        # and so the file; the end of the except clause lets both go.
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=READING_BUSY)
    reading, size_bytes = read
    upsert = insert(ResumeRow).values(
        person_id=person_id,
        size_bytes=size_bytes,
        uploaded_at=func.now(),
        text_state=reading.state,
        text=reading.text,
        text_checked_at=None,
        text_corrected=False,
    )
    # Of two uploads at once by one person the later one stays, whole.
    row = await session.scalar(
        upsert.on_conflict_do_update(
            index_elements=[ResumeRow.person_id],
            set_={
                "size_bytes": upsert.excluded.size_bytes,
                "uploaded_at": upsert.excluded.uploaded_at,
                "text_state": upsert.excluded.text_state,
                "text": upsert.excluded.text,
                "text_checked_at": upsert.excluded.text_checked_at,
                "text_corrected": upsert.excluded.text_corrected,
            },
        ).returning(ResumeRow)
    )
    await session.commit()
    assert row is not None  # an upsert always returns its row
    return Resume(resume=SavedResume(size_bytes=row.size_bytes, uploaded_at=row.uploaded_at))


async def _read_once(
    request: Request, reader: ResumeTextReader, person_id: int
) -> tuple[Reading, int]:
    """What reading the uploaded file gave, and its size. The file goes as this returns."""
    with reader.place(person_id):
        file = await read_pdf(request)
        return await reader.read(file), len(file)


@router.delete("/resume", status_code=status.HTTP_204_NO_CONTENT, responses=SIGN_IN_REQUIRED)
async def remove_resume(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Removes the resume's text and what is known of its file, if there is any."""
    await session.execute(delete(ResumeRow).where(ResumeRow.person_id == person.id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
