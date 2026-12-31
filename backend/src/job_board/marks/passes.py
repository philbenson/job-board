"""The jobs a person passed on and said why, for the interviewer to read.

They change no score: the interviewer may offer a change to the profile, and
the person decides.
"""

from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.marks.order import LATEST_MARK_FIRST
from job_board.models import LeadMark
from job_board.text.addresses_left_out import given_words
from job_board.text.unseen_characters import as_seen

PASSES_READ = 20  # the latest: what they skip now matters more than what they once did
LONGEST_NAME = 200  # of a title or a company, which a board may send at any length


class PassedOn(NamedTuple):
    """One job passed on: its title and company as the person saw them, and their reason
    without the web addresses in it.
    """

    title: str
    company: str
    reason: str


async def passed_lately(session: AsyncSession, person_id: int) -> list[PassedOn]:
    """The person's latest passes that carry a reason."""
    rows = await session.execute(
        select(
            LeadMark.lead["title"].as_string(),
            LeadMark.lead["company"].as_string(),
            LeadMark.reason,
        )
        .where(
            LeadMark.person_id == person_id,
            LeadMark.kind == "passed",
            LeadMark.reason.is_not(None),
        )
        .order_by(*LATEST_MARK_FIRST)
        .limit(PASSES_READ)
    )
    return [
        PassedOn(
            as_seen(title)[:LONGEST_NAME],
            as_seen(company)[:LONGEST_NAME],
            given_words(reason),
        )
        for title, company, reason in rows
    ]
