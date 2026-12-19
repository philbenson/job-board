"""Adding a link to a person's own, under the two caps, and removing one.

Invariant: the caps hold however many requests arrive at once. Adding takes the
person's own row first, so two adds of theirs run one after the other and the
second counts what the first wrote; other people's adds never wait.

A board only links name is read whole, once a day, for as long as a live link
names it, so the caps bound what one person can have read: MOST_LIVE_LINKS at a
time, and MOST_IN_A_DAY over a day, however often they remove one and paste
another. They do not bound what is kept: a closed posting keeps its row and its
description, and nothing deletes either.
"""

from datetime import timedelta
from typing import Literal

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.links.addresses import PostingAddress
from job_board.models import PastedLink, Person

MOST_LIVE_LINKS = 25
MOST_IN_A_DAY = 50  # removed ones included

CapReason = Literal["too-many-links", "too-many-today"]


class CapReached(Exception):
    """The person is at a cap, so nothing was added."""

    def __init__(self, reason: CapReason) -> None:
        super().__init__(reason)
        self.reason: CapReason = reason


async def add_link(
    session: AsyncSession, person_id: int, address: PostingAddress
) -> tuple[int, bool]:
    """The id of the person's live link to ``address``, and whether this call added it.

    One already there is answered as it is, counts as nothing new, and is found
    before the caps are asked, so it is never refused. Commits.
    """
    await session.execute(
        select(Person.id).where(Person.id == person_id).with_for_update(key_share=True)
    )
    there = await session.scalar(
        select(PastedLink.id).where(
            PastedLink.person_id == person_id,
            PastedLink.source == address.source,
            PastedLink.board == address.board,
            PastedLink.external_id == address.external_id,
            PastedLink.removed_at.is_(None),
        )
    )
    if there is not None:
        await session.commit()
        return there, False

    live, today = (
        await session.execute(
            select(
                func.count().filter(PastedLink.removed_at.is_(None)),
                func.count().filter(PastedLink.pasted_at > func.now() - timedelta(days=1)),
            ).where(PastedLink.person_id == person_id)
        )
    ).one()
    if live >= MOST_LIVE_LINKS:
        raise CapReached("too-many-links")
    if today >= MOST_IN_A_DAY:
        raise CapReached("too-many-today")

    added = await session.scalars(
        insert(PastedLink)
        .values(
            person_id=person_id,
            source=address.source,
            board=address.board,
            external_id=address.external_id,
        )
        .returning(PastedLink.id)
    )
    link_id = added.one()
    await session.commit()
    return link_id, True


async def remove_link(session: AsyncSession, person_id: int, link_id: int) -> bool:
    """Mark the person's live link removed; False when they have no such link. Commits."""
    removed = await session.scalar(
        update(PastedLink)
        .where(
            PastedLink.id == link_id,
            PastedLink.person_id == person_id,
            PastedLink.removed_at.is_(None),
        )
        .values(removed_at=func.now())
        .returning(PastedLink.id)
    )
    await session.commit()
    return removed is not None
