"""Reading a failed request to a model, and recording what it says of the person's key.

Invariant: a reason names the failure's kind and never quotes the error's message.
"""

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_key.saved_key import SavedKey, still_saved_row
from job_board.models import ModelKey
from job_board.providers.provider import Provider
from job_board.table_codes import KeyFailure


def failed_requests(provider: Provider) -> tuple[type[Exception], ...]:
    """What a request can fail with: the provider's errors, and ``TimeoutError``, which a limit of
    the caller's own raises.
    """
    return (*provider.errors(), TimeoutError)


def failure_reason(provider: Provider, error: Exception) -> tuple[str, KeyFailure | None]:
    """The reason a failed request stops the work, and what it says of the key.

    A ``TimeoutError`` is the caller's own limit on the whole request, since the client
    does not give up on a reply that keeps arriving.
    """
    if isinstance(error, TimeoutError):
        return "timed-out", None
    return provider.failure_reason(error)


async def mark_key_failure(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    key: SavedKey,
    failure: KeyFailure,
) -> None:
    """Does nothing when the person has saved another key meanwhile."""
    async with sessionmaker() as session, session.begin():
        await session.execute(
            update(ModelKey)
            .where(*still_saved_row(person_id, key))
            .values(failure=failure, failed_at=func.now())
        )
