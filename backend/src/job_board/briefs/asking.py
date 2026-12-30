"""Asking for a brief about one job, ending it, and reading the one a person has.

What a brief is written from is read in the transaction that takes it, and held for its
run. So the day it was asked for is the day the posting is read at, which the page says,
and an edit made while the model writes is an edit since.
"""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.briefs.brief import Brief
from job_board.briefs.copied_words import skill_lines
from job_board.briefs.limits import BRIEFS_A_DAY, STALE_AFTER
from job_board.briefs.listed import BRIEF
from job_board.model_runs.asking import turn_to_ask
from job_board.model_runs.checked_resume import checked_resume
from job_board.model_runs.one_run import Taken
from job_board.models import LeadWriting
from job_board.profiles import profile_of
from job_board.scoring.batch import read_apart, text_to_write_from
from job_board.scoring.posting_text import cut_to_rate
from job_board.scoring.profile_text import profile_text
from job_board.scoring.selection import whole_postings
from job_board.writings.state import WritingOfJob, state_of_job
from job_board.writings.store import Document, Writing, finish, write_down

BRIEFS = Writing(LeadWriting, "a brief", a_day=BRIEFS_A_DAY, stale_after=STALE_AFTER, code=BRIEF)


@dataclass(frozen=True)
class AskedBrief(Taken):
    """A brief taken, with all that it is written from."""

    posting_id: int
    posting: str = field(repr=False)
    profile: str = field(repr=False)
    skills: str = field(repr=False)  # the lines of the profile that a fit may rest on
    resume: str = field(repr=False)


class WrittenBrief(Brief):
    """A brief as its person reads it."""

    id: int = Field(description="Which brief it is, named to throw it away.")
    posting_read_at: datetime = Field(
        description="When the posting was read for it, which is all it says of the company."
    )
    changed: bool = Field(description="Whether the posting has changed since it was read.")


class BriefOfJob(WritingOfJob):
    """What the person has of a brief about one job, and how many more they may ask for."""

    brief: WrittenBrief | None = Field(description="The last one written, until the next is.")


def _digest(posting: str) -> str:
    """What tells one reading of a posting from another: the text that a model is sent of it.

    So a change to how a posting is put to the model marks every brief kept by then as one
    whose posting has changed since.
    """
    return sha256(posting.encode()).hexdigest()


async def take_brief(session: AsyncSession, person_id: int, posting_id: int) -> AskedBrief:
    """Takes a brief, or raises why there can be none, having written nothing. Commits."""
    key = await turn_to_ask(session, BRIEFS, person_id, posting_id)
    resume = await checked_resume(session, person_id)
    profile = await profile_of(session, person_id)
    posting = (await whole_postings(session, [posting_id]))[posting_id]
    brief_id = await write_down(session, BRIEFS, person_id, posting_id)
    await session.commit()
    return AskedBrief(
        brief_id,
        person_id,
        key,
        posting_id=posting_id,
        posting=await read_apart(text_to_write_from, posting),
        profile=profile_text(profile),
        skills=skill_lines(profile),
        resume=resume,
    )


async def end_brief(
    sessionmaker: async_sessionmaker[AsyncSession], asked: AskedBrief, brief: Brief
) -> bool:
    """Keeps the brief, in the place of the job's last one; False when it had ended already."""
    content = {**brief.model_dump(mode="json"), "posting_digest": _digest(asked.posting)}
    return await finish(sessionmaker, BRIEFS, asked.id, asked.person_id, asked.posting_id, content)


def _changed(now: str, digest: str) -> bool:
    """Whether the posting's text is another by now than the one a brief was written from.

    A brief may have been written from the shorter text, which briefs once were. A change
    to the part that it left out goes unnoticed for such a brief alone.
    """
    return digest != _digest(now) and digest != _digest(cut_to_rate(now))


async def _as_shown(session: AsyncSession, document: Document) -> WrittenBrief:
    posting = (await whole_postings(session, [document.posting_id]))[document.posting_id]
    now = await read_apart(text_to_write_from, posting)
    return WrittenBrief.model_validate(
        {
            **document.content,
            "id": document.id,
            "posting_read_at": document.asked_at,
            "changed": _changed(now, document.content["posting_digest"]),
        }
    )


async def brief_of(session: AsyncSession, person_id: int, posting_id: int) -> BriefOfJob | None:
    """What the person has about the posting's job, or None when it is no lead of theirs."""
    found = await state_of_job(session, BRIEFS, person_id, posting_id)
    if found is None:
        return None
    document, state = found
    brief = None if document is None else await _as_shown(session, document)
    return BriefOfJob(brief=brief, **state.model_dump())
