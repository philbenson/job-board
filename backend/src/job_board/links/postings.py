"""Which stored posting a link names."""

from sqlalchemy import Text, and_, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import PastedLink, Posting

# One home for what makes a posting the one a link names.
NAMED_BY_LINK = and_(
    Posting.source == PastedLink.source,
    Posting.board == PastedLink.board,
    cast(Posting.external_id, Text) == PastedLink.external_id,
)


async def pasted_postings(session: AsyncSession, person_id: int) -> frozenset[int]:
    """The ids of the postings the person's live links name, open or not."""
    ids = await session.scalars(
        select(Posting.id)
        .join(PastedLink, NAMED_BY_LINK)
        .where(PastedLink.person_id == person_id, PastedLink.removed_at.is_(None))
    )
    return frozenset(ids)
