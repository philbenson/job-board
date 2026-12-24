"""What the run that makes what a person asked for is given, and how it is told to stop."""

from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.questions.model import QuestionModelFactory


@dataclass(frozen=True)
class QuestionServices:
    """What every run reaches the world through."""

    sessionmaker: async_sessionmaker[AsyncSession] = field(repr=False)
    service_key: bytes = field(repr=False)  # opens the person's sealed key
    model_factory: QuestionModelFactory | None = field(repr=False)


class NoLongerAsked(Exception):
    """The question was ended for this run, or went with its person's data."""
