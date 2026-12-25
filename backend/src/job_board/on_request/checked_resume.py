"""The resume that what a person asks a model for is written from."""

from sqlalchemy.ext.asyncio import AsyncSession

from job_board.on_request.readiness import readiness


class NoCheckedResume(Exception):
    """The person has no resume text that they checked, so nothing was written."""


async def checked_resume(session: AsyncSession, person_id: int) -> str:
    """The text the person checked; raises when there is none."""
    resume = (await readiness(session, person_id)).resume_text
    if resume is None:
        raise NoCheckedResume
    return resume
