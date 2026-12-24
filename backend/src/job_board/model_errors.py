"""Reading a failed request to a model, and recording what it says of the person's key.

Shared by scoring and the interviewer, which both call the model on the
person's own key. A reason names the failure's kind and never quotes the
error's message, which may quote the request. What each error of a provider's
says is read by its own module, in ``job_board.providers``.
"""

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_key.failure import KeyFailure
from job_board.models import ModelKey
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.provider import Provider


def failed_requests(provider: Provider) -> tuple[type[Exception], ...]:
    """What a request timed by its caller can fail with, for an ``except`` before the reason."""
    return (*provider.errors, TimeoutError)


def failure_reason(provider: Provider, error: Exception) -> tuple[str, KeyFailure | None]:
    """The reason a failed request stops the work, and what it says of the key.

    A ``TimeoutError`` is the caller's own limit on the whole request, which a
    reply that keeps arriving passes without the client giving up.
    """
    if isinstance(error, TimeoutError):
        return "timed-out", None
    return provider.failure_reason(error)


async def mark_key_failure(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    sealed_key: bytes,
    failure: KeyFailure,
) -> None:
    """Record the key's failure, unless the person has saved another key meanwhile."""
    async with sessionmaker() as session, session.begin():
        await session.execute(
            update(ModelKey)
            .where(
                ModelKey.person_id == person_id,
                ModelKey.provider == ANTHROPIC.code,
                ModelKey.sealed_key == sealed_key,
                ModelKey.failure.is_(None),
            )
            .values(failure=failure, failed_at=func.now())
        )
