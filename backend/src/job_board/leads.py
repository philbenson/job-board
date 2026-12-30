"""``POST /leads/search``: the open postings scored for the signed-in person, a page at a time.

Asked by ``POST`` because what is looked for goes in the body: ``lead_search``
says why, and what can be asked for.

Invariant: a person sees only leads scored for them. Every row comes through
a score whose ``person_id`` is the signed-in person's.

Invariant: a job listed on several boards is one lead, and the total counts it
once. ``job_board.postings.duplicates`` says which of its postings is shown.

Invariant: the order is total, and the same for every row at one moment. The
leads the person starred come first in every order (``job_board.stars``), and
the order goes on among them as among the rest.
Unless another is asked for, highest rank first, by the person's own weights
(see ``lead_rank``), then the best score, then the order scoring itself uses for
the newest postings: newest published, undated ones after every dated one, then
newest first seen, then the highest id. One clock is read per request, so every
lead is as old as that moment makes it. The next page is read at a later moment,
so a lead whose place in the order moved meanwhile can be on both, or neither.

Invariant: the filters, the order and the groups cover every lead, and the page
is cut last.

Which offices are near, and which companies the person would move for, are
worked out first, from the places and companies of their leads, and handed to
the one statement that ranks them. A posting whose place changes between the
two reads is ranked as elsewhere that once. ``lead_rank`` says what judging by
a list of cities misses. What a place or a company looked for names is worked
out the same way. Reading them is plain code over every lead of theirs, so it
runs in a thread, and the service answers others meanwhile. A person's searches
wait for each other, by ``search_turns``.
"""

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import ColumnElement, Integer, Select, and_, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.briefs.listed import has_brief
from job_board.job_search.places import FoundPlaces, found_for
from job_board.lead_rank import WORKPLACE, PlacesRead, lead_rank, places_read
from job_board.lead_search import LeadSearch, companies_named, conditions, order
from job_board.lead_weights import weights_of
from job_board.models import Person, Posting, PostingForm, ProfileRow, Score
from job_board.postings.duplicates import leads_of, rating_read, stars_of_job
from job_board.profiles.profile import Profile, stored_profile
from job_board.profiles.sections import Places
from job_board.search_turns import SearchTurns
from job_board.table_codes import Workplace
from job_board.tailoring.listed import has_resume
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

log = logging.getLogger(__name__)

# No index orders the leads: the sort runs over one person's scored rows,
# which the unique (person_id, posting_id) index finds, and scoring adds at most
# ``BATCH_SIZE`` (job_board.scoring.batch) of those a run. At 25 a run, a page of
# 100 is four runs' worth of new ratings, with the best on top and the total saying
# how many more there are.
MAX_LEADS = 100


# Invariant: a lead kept with a mark (``LeadMark.lead``) is read back as this
# model however old it is. A new field takes a default, and a field or one of
# its values goes only with a migration of the kept ones.
class Lead(BaseModel):
    """One open posting scored for the person: enough to judge it and follow the link.

    The details from ``fit`` to ``posted_pay_high`` are each null when the
    rating has none: every one of them on a rating made before they were asked
    for. The ``workplace`` is the job board's own, or else the rating's, and
    null when neither gives one.
    """

    posting_id: int
    title: str
    company: str  # the posting's company, or its board's name when the source names none
    location: str | None
    url: str
    source: str  # where the posting was read, such as "jobicy", which asks to be named beside it
    published_at: datetime | None  # when the source first published it, if it says
    score: int = Field(ge=1, le=5)
    reason: str
    scored_at: datetime
    fit: int | None = Field(ge=0, le=100)
    matches: list[str] | None  # what the posting asks for that the person has
    gaps: list[str] | None  # what it asks for that their profile does not show
    pay_ask: int | None  # like the posted pay, whole US dollars a year
    posted_pay_low: int | None
    posted_pay_high: int | None
    workplace: Workplace | None
    rank: int = Field(
        ge=0,
        le=100,
        description=(
            "The weighted share of the four parts the leads are ordered by, after the starred "
            "ones, rounded: two leads that show one rank may still differ."
        ),
    )


class ListedLead(Lead):
    """A lead as the list shows it, with what is true of it now and no kept lead says."""

    starred: bool = Field(
        description="Whether the person starred this job, on any board. Starred leads come first."
    )
    quick_apply: bool | None = Field(
        description=(
            "Whether the application form on this posting's job board asks for at most one "
            "written answer, and no long one. Null when the form is unknown: not read yet, not "
            "published by the board, or not readable. The employer's own site may ask for more."
        )
    )
    has_brief: bool = Field(
        description="Whether the person has a brief about this job, or one is being written."
    )
    has_resume: bool = Field(
        description="Whether the person has a resume tailored for it, or one is being written."
    )
    changed_since_rated: bool = Field(
        description=(
            "Whether the job board dates a change of this posting later than the rating, which "
            "was then made from what it said before. The change may be one that no reader would "
            "notice. False says nothing of a job from any source but Greenhouse, which alone "
            "gives such a date, nor of a posting listed after its rating, which was then made "
            "from another posting of the job."
        )
    )


class Leads(BaseModel):
    """A page of the leads asked for, the starred ones first, and how many there are in all."""

    leads: list[ListedLead]
    total: int


router = APIRouter()


def _described(rank: ColumnElement[Decimal]) -> Select[*tuple[Any, ...]]:
    """What a ``Lead`` is read from, of postings yet to be joined to their scores."""
    return select(
        Posting.id.label("posting_id"),
        Posting.title,
        Posting.company.label("company"),  # worked out, so it has no name of its own
        Posting.location,
        Posting.url,
        Posting.source,
        Posting.first_published_at.label("published_at"),
        Score.score,
        Score.reason,
        Score.scored_at,
        Score.fit,
        Score.matches,
        Score.gaps,
        Score.pay_ask,
        Score.posted_pay_low,
        Score.posted_pay_high,
        WORKPLACE.label("workplace"),
        cast(func.round(rank), Integer).label("rank"),
    )


def is_starred(person_id: int) -> ColumnElement[bool]:
    """Whether the person starred a posting's job, over ``postings``."""
    return stars_of_job(person_id, Posting.job_key).correlate(Posting).exists()


def _changed_since_rated() -> ColumnElement[bool]:
    """Whether the posting's own date of change is later than its rating.

    A change that its board made between the fetcher's last reading and the
    rating is missed: the rating read the older text, and is the later of the two.

    A posting listed after its rating reads one made from another board's. Its
    date is then no change since, so nothing is said of it, even of a change
    that it has later.
    """
    return func.coalesce(
        and_(
            Posting.first_seen_at <= Score.scored_at,
            Posting.source_updated_at > Score.scored_at,
        ),
        False,
    )


def leads_statement(
    person_id: int,
    rank: ColumnElement[Decimal],
    search: LeadSearch,
    *,
    places: FoundPlaces | None,
    companies: list[str] | None,
    now: datetime,
    also: Sequence[ColumnElement[bool]] = (),
    limit: int = MAX_LEADS,
) -> Select[*tuple[Any, ...]]:
    """Up to ``limit`` of the leads asked for, with all that a list says of each, and the count.

    ``also`` is what a lead must be beside what the search says, over the same
    rows ``conditions`` reads, with each posting's form where one was read.
    """
    # One statement for the page and the count, so the two always agree. The
    # window counts every row the joins keep, before the limit cuts the page.
    mine = leads_of(person_id)
    starred = is_starred(person_id)
    found = (
        _described(rank)
        .add_columns(
            starred.label("starred"),
            PostingForm.quick_apply.label("quick_apply"),
            has_brief(person_id).label("has_brief"),
            has_resume(person_id).label("has_resume"),
            _changed_since_rated().label("changed_since_rated"),
            func.count().over().label("total"),
            func.row_number().over(order_by=order(search.sort, starred, rank)).label("standing"),
        )
        .join(mine, mine.c.posting_id == Posting.id)
        .join(Score, Score.id == mine.c.score_id)
        .outerjoin(PostingForm, PostingForm.posting_id == Posting.id)  # its key: one row at most
        .where(*conditions(search, places, companies, now), *also)
        .subquery()
    )
    standing = found.c.standing
    # A company as its leads show it: one that two boards spell in two ways is
    # two groups, as it is to the page, which reads its groups off the names.
    together = (func.min(standing).over(partition_by=found.c.company),) if search.by_company else ()
    return select(found).order_by(*together, standing).offset(search.offset).limit(limit)


async def _profile_of(session: AsyncSession, person_id: int) -> Profile:
    """The person's profile, or an empty one when there is none or it cannot be read."""
    document = await session.scalar(
        select(ProfileRow.document).where(ProfileRow.person_id == person_id)
    )
    if document is None:
        return Profile()
    try:
        return stored_profile(document)
    except ValidationError:
        # The leads are still theirs to read. The error would quote the
        # document, so this names the person alone.
        log.warning("person %d: profile unreadable, leads ranked without it", person_id)
        return Profile()


async def _places_of(
    session: AsyncSession, answer: Places | None, named: Select[str | None, str]
) -> PlacesRead | None:
    """The person's answer about places, read against the places and companies ``named`` gives."""
    if answer is None:
        return None
    if not (answer.offices or answer.relocate_for):  # nothing to look for in them
        return places_read(answer, (), ())
    found = (await session.execute(named.distinct())).all()
    # Plain values only: the session and its rows belong to this thread.
    return await asyncio.to_thread(
        places_read,
        answer,
        {location for location, _ in found if location is not None},
        {company for _, company in found},
    )


async def _rank_for(
    session: AsyncSession, person_id: int, named: Select[str | None, str], now: datetime
) -> ColumnElement[Decimal]:
    """The rank, by the person's weights and profile now, of the postings ``named`` is read from."""
    profile = await _profile_of(session, person_id)
    weights = await weights_of(session, person_id)
    places = await _places_of(session, profile.places, named)
    return lead_rank(weights, pay=profile.pay, places=places, now=now)


async def lead_now(session: AsyncSession, person_id: int, posting_id: int) -> Lead | None:
    """One posting as the person's leads show it, open or closed; None with no rating to read."""
    this_one = Posting.id == posting_id
    rank = await _rank_for(
        session,
        person_id,
        select(Posting.location, Posting.company).where(this_one),
        datetime.now(UTC),
    )
    row = (
        await session.execute(
            _described(rank)
            .join(Score, Score.id == rating_read(Posting, person_id))
            .where(this_one)
        )
    ).one_or_none()
    return None if row is None else Lead.model_validate(row, from_attributes=True)


async def _names_for(
    session: AsyncSession, search: LeadSearch, named: Select[str | None, str]
) -> tuple[FoundPlaces | None, list[str] | None]:
    """The locations and the companies, of those ``named`` gives, that the search names.

    None for the one it does not ask about.
    """
    place, company = search.place, search.company
    if place is None and company is None:
        return None, None
    rows = (await session.execute(named)).all()
    locations = {location or "" for location, _ in rows}
    companies = {company for _, company in rows}

    def read() -> tuple[FoundPlaces | None, list[str] | None]:
        return (
            None if place is None else found_for(place, locations),
            None if company is None else companies_named(company, companies),
        )

    return await asyncio.to_thread(read)


async def leads_found(
    session: AsyncSession,
    person_id: int,
    search: LeadSearch,
    *,
    also: Sequence[ColumnElement[bool]] = (),
    limit: int = MAX_LEADS,
) -> Leads:
    """The person's leads that the search asks for: open postings rated for them.

    ``also`` and ``limit`` are those of ``leads_statement``.
    """
    now = datetime.now(UTC)
    mine = leads_of(person_id)
    named = select(Posting.location, Posting.company).join(mine, mine.c.posting_id == Posting.id)
    rank = await _rank_for(session, person_id, named, now)
    places, companies = await _names_for(session, search, named.distinct())

    def statement(search: LeadSearch) -> Select[*tuple[Any, ...]]:
        return leads_statement(
            person_id,
            rank,
            search,
            places=places,
            companies=companies,
            now=now,
            also=also,
            limit=limit,
        )

    found = (await session.execute(statement(search))).all()
    if found:
        total: int = found[0].total
    else:
        # Past the last lead no row carries the count, so the first one does.
        first = search.model_copy(update={"offset": 0})
        row = (await session.execute(statement(first).limit(1))).first() if search.offset else None
        total = row.total if row else 0
    return Leads(
        leads=[ListedLead.model_validate(row, from_attributes=True) for row in found], total=total
    )


@router.post("/leads/search", responses=SIGN_IN_REQUIRED)
async def search_leads(
    search: LeadSearch,
    request: Request,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Leads:
    """The signed-in person's leads that the search asks for: open postings rated for them."""
    # Gives back the connection that signing in used, so that a search waiting for
    # its turn keeps none.
    await session.commit()
    turns: SearchTurns = request.app.state.search_turns
    async with turns.of(person.id):
        return await leads_found(session, person.id, search)
