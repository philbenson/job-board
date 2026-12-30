"""The text of a resume that its person has checked, for a model to write from."""

from sqlalchemy.ext.asyncio import AsyncSession

from job_board.model_runs.readiness import readiness


class NoCheckedResume(Exception):
    """The person has no resume text that they checked, so nothing was written."""


async def checked_resume(session: AsyncSession, person_id: int) -> str:
    resume = (await readiness(session, person_id)).resume_text
    if resume is None:
        raise NoCheckedResume
    return resume
