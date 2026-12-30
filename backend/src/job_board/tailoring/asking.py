"""Asking for a resume to be cut for one job, ending it, and reading the one a person has.

What it is written from is read in the transaction that takes it, and held for its run. So
a resume uploaded while the model writes is one uploaded since, and the page says so.

Invariant: what the person changed in one is never replaced by a page that does not show
their changes. So whoever asks for the next names the one it shows, and how often that
one was changed by then.
"""

from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_runs.asking import turn_to_ask
from job_board.model_runs.checked_resume import checked_resume
from job_board.model_runs.one_run import Taken
from job_board.model_runs.readiness import readiness
from job_board.models import LeadWriting
from job_board.scoring.batch import read_apart, text_to_write_from
from job_board.scoring.selection import whole_postings
from job_board.tailoring.limits import RESUMES_A_DAY, STALE_AFTER
from job_board.tailoring.listed import RESUME
from job_board.tailoring.own_lines import own_lines
from job_board.tailoring.tailored import Tailored, as_text
from job_board.writings.state import WritingOfJob, state_of_job
from job_board.writings.store import Document, Writing, finish, held, write_down

RESUMES = Writing(
    LeadWriting, "a tailored resume", a_day=RESUMES_A_DAY, stale_after=STALE_AFTER, code=RESUME
)


@dataclass(frozen=True)
class AskedResume(Taken):
    """One taken, with all that it is written from."""

    posting_id: int
    posting: str = field(repr=False)
    own: list[str] = field(repr=False)  # the lines of the resume, the first of them line 1


class AsShown(BaseModel):
    """Which resume a page shows, and how often its person had changed it by then."""

    model_config = ConfigDict(extra="forbid")

    resume: int = Field(ge=1, description="Its id.")
    edits: int = Field(ge=0, description="How often it was changed, as the page read it.")

    @classmethod
    def of(cls, document: Document) -> AsShown:
        """How a page that shows the document as it stands names it."""
        return cls(resume=document.id, edits=document.content["edits"])


class ChangedSince(Exception):
    """The one that stands holds changes of the person's that the page does not show."""


class WrittenResume(Tailored):
    """A tailored resume as its person reads it."""

    id: int = Field(description="Which one it is, named to change it or to throw it away.")
    resume_read_at: datetime = Field(
        description="When their resume and the posting were read for it."
    )
    changed: bool = Field(
        description="Whether the text they last checked of their resume is another by now, or gone."
    )
    text: str = Field(description="The whole of what was written, as plain text.")
    edited: str | None = Field(
        description="Their own text in its place, once they changed it, which nothing checks."
    )
    edits: int = Field(
        description="How often they changed it, or went back to what was written: named with "
        "its id, so that a page left open changes nothing it does not show."
    )


class ResumeOfJob(WritingOfJob):
    """What the person has of a resume cut for one job, and how many more they may ask for."""

    resume: WrittenResume | None = Field(description="The last one written, until the next is.")


async def take_resume(
    session: AsyncSession, person_id: int, posting_id: int, shown: AsShown | None = None
) -> AskedResume:
    """Takes one, or raises why there can be none, having written nothing. Commits.

    ``shown`` is the one it would replace, as the page of whoever asks shows it.
    """
    key = await turn_to_ask(session, RESUMES, person_id, posting_id)
    stands = await held(session, RESUMES, person_id, posting_id)
    if stands is not None and stands.content["edited"] is not None and shown != AsShown.of(stands):
        raise ChangedSince
    resume = await checked_resume(session, person_id)
    posting = (await whole_postings(session, [posting_id]))[posting_id]
    asked_id = await write_down(session, RESUMES, person_id, posting_id)
    await session.commit()
    return AskedResume(
        asked_id,
        person_id,
        key,
        posting_id=posting_id,
        posting=await read_apart(text_to_write_from, posting),
        own=own_lines(resume),
    )


async def end_resume(
    sessionmaker: async_sessionmaker[AsyncSession], asked: AskedResume, written: Tailored
) -> bool:
    """Keeps it, in the place of the job's last one; False when it had ended already."""
    content = {**written.model_dump(mode="json"), "edited": None, "edits": 0}
    return await finish(sessionmaker, RESUMES, asked.id, asked.person_id, asked.posting_id, content)


async def _is_another_by_now(session: AsyncSession, person_id: int, source: list[str]) -> bool:
    """Whether the text they last checked is not the one these lines are of.

    Told by all but the spaces and line breaks, which part the lines and are not kept.
    """
    now = (await readiness(session, person_id)).resume_text
    return now is None or "".join(now.split()) != "".join("".join(source).split())


async def _as_shown(session: AsyncSession, person_id: int, document: Document) -> WrittenResume:
    written = Tailored.model_validate(document.content)
    return WrittenResume.model_validate(
        {
            **document.content,
            "id": document.id,
            "resume_read_at": document.asked_at,
            "changed": await _is_another_by_now(session, person_id, written.source),
            "text": as_text(written),
        }
    )


async def resume_of(session: AsyncSession, person_id: int, posting_id: int) -> ResumeOfJob | None:
    """What the person has for the posting's job, or None when it is no lead of theirs."""
    found = await state_of_job(session, RESUMES, person_id, posting_id)
    if found is None:
        return None
    document, state = found
    resume = None if document is None else await _as_shown(session, person_id, document)
    return ResumeOfJob(resume=resume, **state.model_dump())
