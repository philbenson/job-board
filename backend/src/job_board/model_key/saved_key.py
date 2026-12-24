"""The key a person saved, still sealed, and the provider it is of, both as its row says.

Whoever asks a model on a person's key holds this, never the provider alone, so
a key is opened for the provider it was sealed for and sent to no other.
"""

from dataclasses import dataclass, field

from sqlalchemy import ColumnElement

from job_board.models import ModelKey
from job_board.providers.named import PROVIDERS, provider_named
from job_board.providers.provider import Provider


@dataclass(frozen=True)
class SavedKey:
    provider: Provider = field(repr=False)
    # Sealed, so it says nothing without the service key; kept out of the repr regardless.
    sealed: bytes = field(repr=False)


def saved_key(provider: str, sealed: bytes) -> SavedKey:
    return SavedKey(provider_named(provider), sealed)


def of_a_provider_known_here() -> ColumnElement[bool]:
    """For every query that picks a person's key to use or to show.

    A deploy's migration may let in the keys of one more provider while the build
    before it still serves and scores. That build can do nothing with such a key,
    so to it the person has none.
    """
    return ModelKey.provider.in_(PROVIDERS)
