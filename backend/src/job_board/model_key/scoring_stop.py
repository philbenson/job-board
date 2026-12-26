"""Why a batch of scoring last stopped on a saved key, when its owner can do something about it.

``spend-limit``: the account has reached a limit on its spending, which lifts
with time or once it is raised. ``rate-limited``: the provider is limiting its
requests, which soon passes, but not on a Google key whose project has no
billing, since Google may refuse it so for good. ``billing-or-country``: Google
refused either a project without billing or the country this service asks from.

Unlike a failure, none of these stops the service using the key: the next batch
asks again. Scoring runs with nobody there to be told, so the reason is kept
beside the key, for the person to read with it. The other ends of a batch are
left out: they pass by themselves, mark the key as failed, or are the
operator's to put right.
"""

from typing import Literal, cast, get_args

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.model_key.saved_key import SavedKey, still_saved_row
from job_board.models import ModelKey

ScoringStop = Literal["spend-limit", "rate-limited", "billing-or-country"]


def scoring_stop(reason: str) -> ScoringStop | None:
    """The reason a request failed, if it is one of these."""
    return cast(ScoringStop, reason) if reason in get_args(ScoringStop) else None


async def keep_scoring_stop(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    key: SavedKey,
    stop: ScoringStop | None,
) -> None:
    """Keep why scoring stopped, or forget it, unless the person has saved another key meanwhile."""
    async with sessionmaker() as session, session.begin():
        await session.execute(
            update(ModelKey)
            .where(*still_saved_row(person_id, key))
            .values(scoring_stopped=stop, scoring_stopped_at=None if stop is None else func.now())
        )
