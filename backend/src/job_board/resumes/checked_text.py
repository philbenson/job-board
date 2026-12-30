"""The checked resume: the only copy of a resume's text that a model is given."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import ResumeRow


async def text_they_checked(session: AsyncSession, person_id: int) -> str | None:
    """The resume's text once the person checked it, or None when they have none or have not."""
    return await session.scalar(
        select(ResumeRow.text).where(
            ResumeRow.person_id == person_id, ResumeRow.text_checked_at.is_not(None)
        )
    )
