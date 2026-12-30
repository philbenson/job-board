"""The key a person saved, still sealed, and the provider it is of, both as its row says.

Whoever asks a model on a person's key holds this, never the provider alone, so
a key is opened for the provider it was sealed for and sent to no other.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import BigInteger, ColumnElement, any_, exists, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import ModelKey
from job_board.providers.named import PROVIDERS, provider_named
from job_board.providers.provider import Provider


@dataclass(frozen=True)
class SavedKey:
    provider: Provider = field(repr=False)
    # Sealed, so it says nothing without the service key; kept out of the repr regardless.
    sealed: bytes = field(repr=False)
    saved_at: datetime  # when its provider accepted it, as the row says

    @property
    def mark(self) -> str:
        """Tells this key from any other the person saves, and says nothing of it."""
        return self.saved_at.astimezone(UTC).isoformat()


def saved_key(provider: str, sealed: bytes, saved_at: datetime) -> SavedKey:
    return SavedKey(provider_named(provider), sealed, saved_at)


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


async def sealed_keys_of(session: AsyncSession, people: list[int]) -> Sequence[bytes]:
    """The keys that these people saved, of a provider known here, still sealed, refused or not."""
    sealed_keys = await session.scalars(
        select(ModelKey.sealed_key).where(
            ModelKey.person_id == any_(literal(people, ARRAY(BigInteger))),
            of_a_provider_known_here(),
        )
    )
    return sealed_keys.all()


async def still_saved(session: AsyncSession, person_id: int, key: SavedKey) -> bool:
    """Whether the key a run holds is still the person's, with no failure recorded.

    Asked before each request on the key: a person who removes or replaces it expects
    nothing more to be spent on it, however far a run on it has come.
    """
    return bool(await session.scalar(select(exists().where(*still_saved_row(person_id, key)))))


def still_saved_row(person_id: int, key: SavedKey) -> tuple[ColumnElement[bool], ...]:
    """The person's row while it holds this key with no failure, for whatever asks or marks it."""
    return (
        ModelKey.person_id == person_id,
        ModelKey.provider == key.provider.code,
        ModelKey.sealed_key == key.sealed,
        ModelKey.failure.is_(None),
    )


def of_a_provider_known_here() -> ColumnElement[bool]:
    """For every query that picks a person's key to use or to show.

    A deploy's migration may let in the keys of one more provider while the build
    before it still serves and scores. That build can do nothing with such a key,
    so to it the person has none.
    """
    return ModelKey.provider.in_(PROVIDERS)
