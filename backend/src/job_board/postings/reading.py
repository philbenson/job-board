"""Postings read by number, and the text a model is sent of one."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Posting
from job_board.postings.posting_text import (
    MAX_DESCRIPTION_CHARACTERS,
    MAX_DESCRIPTION_TO_WRITE_FROM,
    posting_text,
)


@dataclass(frozen=True)
class ChosenPosting:
    id: int
    title: str
    company: str
    company_is_the_board: bool  # the source named none, so the board's name stands in
    location: str | None
    workplace: str | None
    pay_summary: str | None
    source_level: str | None
    content_html: str | None = field(repr=False)


async def whole_postings(session: AsyncSession, ids: Sequence[int]) -> dict[int, ChosenPosting]:
    rows = await session.execute(
        select(  # in the order of ``ChosenPosting``'s fields
            Posting.id,
            Posting.title,
            Posting.company,
            Posting.company_name.is_(None),
            Posting.location,
            Posting.workplace,
            Posting.pay_summary,
            Posting.source_level,
            Posting.content_html,
        ).where(Posting.id.in_(ids))
    )
    return {row[0]: ChosenPosting(*row) for row in rows}


async def is_open(session: AsyncSession, posting_id: int) -> bool | None:
    """Whether a posting is still open, or None when there is no such posting."""
    return await session.scalar(select(Posting.closed_at.is_(None)).where(Posting.id == posting_id))


async def is_there_to_stay(session: AsyncSession, posting_id: int) -> bool:
    """Whether there is such a posting, which cannot be removed then until the transaction ends.

    For a write that refers to it and does not hold the person's row, as the removal of a job of
    their own does: the database would refuse the write once the job went.
    """
    held = select(Posting.id).where(Posting.id == posting_id)
    found = await session.scalar(held.with_for_update(read=True, key_share=True))
    return found is not None


def text_to_rate(posting: ChosenPosting) -> str:
    """What a model is sent of one posting to rate it, or to answer a question about it."""
    return _text(posting, MAX_DESCRIPTION_CHARACTERS)


def text_to_write_from(posting: ChosenPosting) -> str:
    """What a model is sent of the one posting that it writes about, with more of a long one.

    A kept brief says that its posting has changed once this gives another text of it.
    """
    return _text(posting, MAX_DESCRIPTION_TO_WRITE_FROM)


async def read_apart(text: Callable[[ChosenPosting], str], posting: ChosenPosting) -> str:
    """One of the two texts above, for wherever a person waits for it.

    The HTML of a very long posting can take seconds to read, and outside a thread
    everyone else would wait for that too.
    """
    return await asyncio.to_thread(text, posting)


def _text(posting: ChosenPosting, longest_description: int) -> str:
    return posting_text(
        title=posting.title,
        company=posting.company,
        company_is_the_board=posting.company_is_the_board,
        location=posting.location,
        workplace=posting.workplace,
        pay_summary=posting.pay_summary,
        source_level=posting.source_level,
        content_html=posting.content_html,
        longest_description=longest_description,
    )
