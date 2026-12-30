"""What a run needs of the person before any model is asked: a working key, a checked resume."""

from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from job_board.model_key.saved_key import SavedKey, working_key
from job_board.resumes.checked_text import text_they_checked

Missing = Literal["working-key", "checked-resume-text"]


@dataclass(frozen=True)
class Readiness:
    key: SavedKey | None  # None too when its provider refused it
    resume_text: str | None = field(repr=False)  # once the person checked it

    @property
    def missing(self) -> list[Missing]:
        missing: list[Missing] = []
        if self.key is None:
            missing.append("working-key")
        if self.resume_text is None:
            missing.append("checked-resume-text")
        return missing


async def readiness(session: AsyncSession, person_id: int) -> Readiness:
    resume_text = await text_they_checked(session, person_id)
    return Readiness(await working_key(session, person_id), resume_text)
