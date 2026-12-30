"""What a run needs of the person before any model is asked: a working key, a checked resume."""

from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.model_key.saved_key import SavedKey, of_a_provider_known_here, saved_key
from job_board.models import ModelKey, ResumeRow

# What a start still needs: a key its provider has not refused, and the resume's
# text as the person checked it.
Missing = Literal["working-key", "checked-resume-text"]


@dataclass(frozen=True)
class Readiness:
    """What a run needs from the person's other rows."""

    key: SavedKey | None  # the person's, unless its provider refused it
    resume_text: str | None = field(repr=False)  # the resume's text, once the person checked it

    @property
    def missing(self) -> list[Missing]:
        missing: list[Missing] = []
        if self.key is None:
            missing.append("working-key")
        if self.resume_text is None:
            missing.append("checked-resume-text")
        return missing


async def working_key(session: AsyncSession, person_id: int) -> SavedKey | None:
    """The person's key, or None when they have none or its provider refused it."""
    keys = await session.execute(
        select(ModelKey.provider, ModelKey.sealed_key, ModelKey.checked_at).where(
            ModelKey.person_id == person_id,
            of_a_provider_known_here(),
            ModelKey.failure.is_(None),
        )
    )
    key = keys.first()
    return None if key is None else saved_key(*key)


async def readiness(session: AsyncSession, person_id: int) -> Readiness:
    resume_text = await session.scalar(
        select(ResumeRow.text).where(
            ResumeRow.person_id == person_id, ResumeRow.text_checked_at.is_not(None)
        )
    )
    return Readiness(await working_key(session, person_id), resume_text)
