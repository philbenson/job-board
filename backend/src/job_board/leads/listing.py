"""A person's leads: the open jobs rated for them or added by them, a page at a time.

In place of the open ones the list can give the closed (``LeadFilters.closed``), by the same
filters and in the same order.

Invariant: a person sees only what is theirs. Every row of the list comes through ``leads_of``
or ``closed_leads_of``, and a posting read by its number (``lead_now``) through
``theirs_to_act_on``.

Invariant: a job listed on several boards is one lead, and the total counts it
once. ``job_board.postings.duplicates`` says which of its postings is shown.

Invariant: the order, which ``order`` in ``search_request.py`` gives, leaves no two
leads level. One clock is read per request, so every lead is as old as that moment
makes it. The next page is read at a later moment, so a lead whose place in the order
moved meanwhile can be on both, or neither.

Invariant: the filters, the order and the groups cover every lead, and the page
is cut last.

Which offices are near, and which companies the person would move for, are
worked out first, from the places and companies of their leads, and handed to
the one statement that ranks them. A posting whose place changes between the
two reads is ranked as elsewhere that once. Going through the places and companies
is plain code over every lead of theirs, so it runs in a thread, and the service
answers others meanwhile.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import (
    ColumnElement,
    Integer,
    Select,
    Subquery,
    and_,
    cast,
    exists,
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_search.places import FoundPlaces, found_for
from job_board.leads.listed_writings import has_each_writing
from job_board.leads.rank import WORKPLACE, PlacesRead, lead_rank, places_read
from job_board.leads.search_request import LeadSearch, companies_named, conditions, order
from job_board.leads.weights import weights_of
from job_board.models import JobNotes, Posting, PostingForm, Score
from job_board.postings.duplicates import (
    closed_leads_of,
    keeps_documents,
    leads_of,
    notes_by_posting,
    rating_read,
    stars_of_job,
    theirs_to_act_on,
)
from job_board.profiles.profile import Profile, profile_of
from job_board.profiles.sections import Places
from job_board.table_codes import OWN, Workplace

log = logging.getLogger(__name__)

MAX_LEADS = 100


# Invariant: a lead kept with a mark (``LeadMark.lead``) is read back as this
# model however old it is. A new field takes a default, and a field or one of
# its values goes only with a migration of the kept ones.
class Lead(BaseModel):
    """One posting that is the person's to act on: enough to judge it and follow the link.

    The ``score``, the ``reason`` and ``scored_at`` come together, and are null
    when the job has no rating. The details from ``fit`` to ``posted_pay_high``
    are each null when the rating has none: every one of them on a rating made
    before they were asked for. The ``workplace`` is the job board's own, or
    else the rating's, and null when neither gives one.
    """

    # So that the description promises every field, with a default or without.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    posting_id: int
    title: str
    company: str  # the posting's company, or its board's name when the source names none
    location: str | None
    url: str
    source: str  # where the posting was read, such as "jobicy", which asks to be named beside it
    published_at: datetime | None  # when the source first published it, if it says
    score: int | None = Field(ge=1, le=5)
    reason: str | None
    scored_at: datetime | None
    own_fit: int | None = Field(
        default=None,
        ge=1,
        le=5,
        description=(
            "How well the person says the job fits them, on the scale of the score. Null when "
            "they have not said."
        ),
    )
    fit: int | None = Field(ge=0, le=100)
    matches: list[str] | None
    gaps: list[str] | None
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


def address_to_keep(lead: Lead) -> str:
    """The address for a copy of the lead that is kept.

    It is empty for a job that the person added. The copy would outlive a correction of the job,
    and keep an address that they took back.
    """
    return "" if lead.source == OWN else lead.url


class ListedLead(Lead):
    """A lead as the list shows it, with what is true of it now and no kept lead says."""

    closed_at: datetime | None = Field(
        description="When the service closed the posting: its board no longer listed it, its own "
        "end date had passed, or no pasted link named its board any more. In the last two cases "
        "the employer may still take applications. For a job that the person added, the day they "
        "gave. Null while it is open."
    )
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
            "notice. Of a job that the person added, whether they have corrected its words since. "
            "Of the boards, Greenhouse alone gives such a date, so False says nothing of a job "
            "from another, nor of a posting listed after its rating, which was then made from "
            "another posting of the job."
        )
    )
    still_weighing: str | None = Field(
        description="Why the person is still weighing the job, in their words. Null when they are "
        "not."
    )
    noted: bool = Field(description="Whether the person keeps a note beside this job.")
    keeps_documents: bool = Field(
        description="Whether the person keeps documents of their own beside this job."
    )


class Leads(BaseModel):
    """A page of the leads asked for, the starred ones first, and how many there are in all."""

    leads: list[ListedLead]
    total: int
    weighing: bool = Field(
        description=(
            "Whether the person is still weighing any job at all, whatever was asked for, so that "
            "nobody else need be offered to find those jobs alone."
        )
    )


# What a list says of the person's note on a job, over a statement ``beside_the_notes``.
OF_A_NOTE = (
    JobNotes.own_fit,
    JobNotes.still_weighing,
    JobNotes.id.is_not(None).label("noted"),
)


def beside_the_notes(
    statement: Select[*tuple[Any, ...]], person_id: int
) -> Select[*tuple[Any, ...]]:
    """The statement, which is over ``postings``, with the row of ``job_notes`` that answers
    for each, where the person keeps one.
    """
    notes = notes_by_posting(person_id)
    return statement.outerjoin(notes, notes.c.posting_id == Posting.id).outerjoin(
        JobNotes, JobNotes.id == notes.c.note_id
    )


def _described(rank: ColumnElement[Decimal], person_id: int) -> Select[*tuple[Any, ...]]:
    """What a ``Lead`` is read from, of postings that the caller joins to their scores.

    A posting that the join leaves without one is a lead with no rating.
    """
    said = select(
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
        *OF_A_NOTE,
        Score.fit,
        Score.matches,
        Score.gaps,
        Score.pay_ask,
        Score.posted_pay_low,
        Score.posted_pay_high,
        WORKPLACE.label("workplace"),
        cast(func.round(rank), Integer).label("rank"),
    )
    return beside_the_notes(said.select_from(Posting), person_id)


# Over ``postings`` joined to the forms read for them. Null when the form is unknown.
QUICK_APPLY = PostingForm.quick_apply


def is_starred(person_id: int) -> ColumnElement[bool]:
    """An expression over ``postings``."""
    return stars_of_job(person_id, Posting.job_key).correlate(Posting).exists()


def _changed_since_rated() -> ColumnElement[bool]:
    """Whether the posting's own date of change is later than its rating.

    A rating is dated by when it read the posting, so a change made while the model answered
    is seen. One that its board made between the fetcher's last reading and the rating is
    missed: the rating read the older text, and is the later of the two.

    A posting listed after its rating shows one made from another board's posting,
    of which its own date of change says nothing. The answer for it is False, even
    after a later change.
    """
    return func.coalesce(
        and_(
            Posting.first_seen_at <= Score.scored_at,
            Posting.source_updated_at > Score.scored_at,
        ),
        False,
    )


def _asked_of(person_id: int, search: LeadSearch) -> Subquery:
    """The leads that the search's filters choose from: the open ones or the closed."""
    return closed_leads_of(person_id) if search.closed else leads_of(person_id)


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
    # One statement for the page and the count, so the two always agree. No index orders it: the
    # sort runs over one person's leads, which are found by their ratings and by their own jobs.
    mine = _asked_of(person_id, search)
    starred = is_starred(person_id)
    found = (
        _described(rank, person_id)
        .add_columns(
            Posting.closed_at,
            starred.label("starred"),
            QUICK_APPLY.label("quick_apply"),
            *has_each_writing(person_id),
            keeps_documents(person_id).label("keeps_documents"),
            _changed_since_rated().label("changed_since_rated"),
            func.count().over().label("total"),
            func.row_number().over(order_by=order(search.sort, starred, rank)).label("standing"),
        )
        .join(mine, mine.c.posting_id == Posting.id)
        .outerjoin(Score, Score.id == mine.c.score_id)
        .outerjoin(PostingForm, PostingForm.posting_id == Posting.id)  # its key: one row at most
        .where(*conditions(search, places, companies, now), *also)
        .subquery()
    )
    standing = found.c.standing
    # A company that two boards spell in two ways is two groups, as it is to the page, which
    # reads its groups off the names.
    together = (func.min(standing).over(partition_by=found.c.company),) if search.by_company else ()
    return select(found).order_by(*together, standing).offset(search.offset).limit(limit)


async def _readable_profile(session: AsyncSession, person_id: int) -> Profile:
    """The person's profile, or an empty one when it cannot be read."""
    try:
        return await profile_of(session, person_id)
    except ValidationError:
        # The leads are still theirs to read. The error would quote the
        # document, so this names the person alone.
        log.warning("person %d: profile unreadable, leads ranked without it", person_id)
        return Profile()


@dataclass
class _NamedOnce:
    """The places and companies that some postings name, asked of the database once at most.

    For a list of leads the question costs about as much as the list itself, and
    both the rank and the search can need the answer.
    """

    session: AsyncSession
    of_each_posting: Select[str | None, str]
    _pairs: list[tuple[str | None, str]] | None = field(default=None, init=False)

    async def pairs(self) -> list[tuple[str | None, str]]:
        """Each place with a company that has a posting there."""
        if self._pairs is None:
            rows = await self.session.execute(self.of_each_posting.distinct())
            # Plain values, for a thread to read: the session and its rows belong to this one.
            self._pairs = [(location, company) for location, company in rows]
        return self._pairs


async def _places_of(answer: Places | None, named: _NamedOnce) -> PlacesRead | None:
    if answer is None:
        return None
    if not (answer.offices or answer.relocate_for):  # nothing to look for in them
        return places_read(answer, (), ())
    found = await named.pairs()
    return await asyncio.to_thread(
        places_read,
        answer,
        {location for location, _ in found if location is not None},
        {company for _, company in found},
    )


async def _rank_for(
    session: AsyncSession, person_id: int, named: _NamedOnce, now: datetime
) -> ColumnElement[Decimal]:
    """The rank of the postings that ``named`` is read from."""
    profile = await _readable_profile(session, person_id)
    weights = await weights_of(session, person_id)
    places = await _places_of(profile.places, named)
    return lead_rank(weights, pay=profile.pay, places=places, now=now)


async def lead_now(session: AsyncSession, person_id: int, posting_id: int) -> Lead | None:
    """The posting may be open or closed, and have no rating. None when it is not theirs to
    act on.
    """
    this_one = and_(Posting.id == posting_id, theirs_to_act_on(person_id))
    rank = await _rank_for(
        session,
        person_id,
        _NamedOnce(session, select(Posting.location, Posting.company).where(this_one)),
        datetime.now(UTC),
    )
    row = (
        await session.execute(
            _described(rank, person_id)
            .outerjoin(Score, Score.id == rating_read(Posting, person_id))
            .where(this_one)
        )
    ).one_or_none()
    return None if row is None else Lead.model_validate(row, from_attributes=True)


async def _names_for(
    search: LeadSearch, named: _NamedOnce
) -> tuple[FoundPlaces | None, list[str] | None]:
    """The locations and the companies, of those ``named`` gives, that the search names:
    None for the one it does not ask about.
    """
    place, company = search.place, search.company
    if place is None and company is None:
        return None, None
    pairs = await named.pairs()
    # The empty string stands for a posting that names no place, as ``found_for`` reads it.
    locations = {location or "" for location, _ in pairs}
    companies = {company for _, company in pairs}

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
    """``also`` and ``limit`` are those of ``leads_statement``."""
    now = datetime.now(UTC)
    mine = _asked_of(person_id, search)
    named = _NamedOnce(
        session,
        select(Posting.location, Posting.company).join(mine, mine.c.posting_id == Posting.id),
    )
    rank = await _rank_for(session, person_id, named, now)
    places, companies = await _names_for(search, named)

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
    weighed = exists().where(JobNotes.person_id == person_id, JobNotes.still_weighing.is_not(None))
    return Leads(
        leads=[ListedLead.model_validate(row, from_attributes=True) for row in found],
        total=total,
        weighing=bool(await session.scalar(select(weighed))),
    )
