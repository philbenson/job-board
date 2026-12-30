"""Who is scored, and the open postings left to rate for each;
``job_board.scoring.selection`` picks a batch from those.

A person is scored when they have a key of a provider known here, with no
recorded failure, and at least one target title. No profile, a profile without
titles and an empty list of titles all mean no titles. A person scored is rated
against their whole profile.

Each job is rated once, so the schedule waits until a profile has gone
SETTLED_AFTER without a change: a person's first ratings would otherwise be made
against a profile they are still filling in. The wait is ``people_on_schedule``'s
alone. Whoever runs the command asks for ratings now, and the scoring function
asks ``eligible_people`` whose keys open, which has nothing to do with it.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import Row, Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.model_key.saved_key import SavedKey, of_a_provider_known_here, saved_key
from job_board.models import ModelKey, Person, Posting, ProfileRow
from job_board.postings.duplicates import still_to_be_rated
from job_board.profiles import Profile, stored_profile

SETTLED_AFTER = timedelta(minutes=30)

log = logging.getLogger(__name__)

# A person's id, their key's provider, the key sealed, when it was saved, and their profile.
type _Columns = tuple[int, str, bytes, datetime, dict[str, Any] | None]


@dataclass(frozen=True)
class Candidate:
    person_id: int
    # The person's own words, kept out of every repr and so out of every traceback.
    profile: Profile = field(repr=False)
    key: SavedKey


@dataclass(frozen=True)
class OnSchedule:
    """The people with a working key, as the schedule treats them, each list in order of id."""

    ready: list[int]
    changing: list[int]  # to be scored once their profile has settled
    unreadable: list[int]  # nobody can say whether they are to be scored


def _with_a_working_key() -> Select[*_Columns]:
    return (
        select(
            Person.id,
            ModelKey.provider,
            ModelKey.sealed_key,
            ModelKey.checked_at,
            ProfileRow.document,
        )
        .join(
            ModelKey,
            and_(
                ModelKey.person_id == Person.id,
                of_a_provider_known_here(),
                ModelKey.failure.is_(None),
            ),
        )
        .outerjoin(ProfileRow, ProfileRow.person_id == Person.id)
        .order_by(Person.id)
    )


def _candidate(row: Row[*_Columns]) -> Candidate | Literal["unreadable"] | None:
    person_id, provider, sealed, saved_at, document = row
    if document is None:
        return None
    try:
        profile = stored_profile(document)
    except ValidationError:
        # The error would quote the document, so it names the person alone.
        log.warning("person %d: profile unreadable, not scored", person_id)
        return "unreadable"
    if not profile.target_titles:
        return None
    return Candidate(person_id, profile, saved_key(provider, sealed, saved_at))


async def eligible_people(session: AsyncSession) -> list[int]:
    """Everyone to score, in order of id."""
    rows = await session.execute(_with_a_working_key())
    return [found.person_id for row in rows if isinstance(found := _candidate(row), Candidate)]


async def people_on_schedule(session: AsyncSession) -> OnSchedule:
    rows = (await session.execute(_with_a_working_key())).all()
    # Asked after the profiles are read, so one saved between the two is held back.
    changed = set(
        await session.scalars(
            select(ProfileRow.person_id).where(ProfileRow.updated_at > func.now() - SETTLED_AFTER)
        )
    )
    people = OnSchedule([], [], [])
    for row in rows:
        found = _candidate(row)
        if found == "unreadable":
            people.unreadable.append(row[0])
        elif found is not None:
            (people.changing if row[0] in changed else people.ready).append(row[0])
    return people


async def candidate(session: AsyncSession, person_id: int) -> Candidate | None:
    """This person, if they are still to be scored, kept from being deleted until the caller ends.

    The caller goes on to change rows of theirs. A deletion holds the person's
    row before it takes any other, so a transaction that held one of the others
    first would leave each waiting for the other.
    """
    found = _with_a_working_key().where(Person.id == person_id)
    kept = found.with_for_update(read=True, key_share=True, of=Person)
    row = (await session.execute(kept)).first()
    read = None if row is None else _candidate(row)
    return read if isinstance(read, Candidate) else None


async def unscored_postings(
    session: AsyncSession, person_id: int
) -> Sequence[Row[int, str, str, str | None, str | None, str, str, str, bool]]:
    """Every open posting left to rate for this person, newest first, without its description.

    Each comes with the four values ``job_board.postings.duplicates.one_board_each``
    reads: of a job listed on several boards, every posting left is here.

    Newest by when the source first published them; postings without that date
    come after every dated one. Ties fall to the newest first seen, then the
    highest id, so the order is total and a batch never depends on chance.
    """
    left = still_to_be_rated(person_id)
    rows = await session.execute(
        select(
            Posting.id,
            Posting.title,
            Posting.company,
            Posting.location,
            Posting.workplace,
            left.c.job_key,
            left.c.source,
            left.c.board,
            left.c.fresh,
        )
        .join(left, left.c.posting_id == Posting.id)
        .order_by(
            Posting.first_published_at.desc().nulls_last(),
            Posting.first_seen_at.desc(),
            Posting.id.desc(),
        )
    )
    return rows.all()
