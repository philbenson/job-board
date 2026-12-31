"""The rank of a lead, out of 100, worked out by PostgreSQL.

Each of four parts gives a mark from 0 to 1, weighed by the person's own weights
(see ``weights.py``). A part that cannot be known gets a fixed middle mark instead of
dropping out, so a posting that says little stays comparable with one that says a lot.
A job rated 1 ranks 0, whatever its parts would give: 1 is what a deal-breaker or an
earlier application scores, and no pay or newness makes up for either.

What the person noted beside a job stands in for what its rating does not say, or for the
whole of one that it lacks: their own fit for the score, and the pay and the office days
that they looked up for those that the model read. A rating goes first in each.

``job_board.job_search.places``, which the search uses too, judges whether an office is
near and whether its company is one the person would move for. It judges by a list of
cities, each standing for its whole metropolitan area. A suburb or small town the list
lacks is elsewhere, and so is a posting that names only a state or a country, or whose
place is too long to read. Two listed cities of one name are both near unless the person
typed the state.

A lead may show an open posting while its rating was read from another copy of
the same job, closed or gone stale since (see ``job_board.postings.duplicates``). Then
the newness, the location, the company and the workplace the job board gives are the
open posting's, and what the model read is the copy's.

Everything here is over ``postings`` joined to ``scores`` and to ``job_notes``, by joins
that may leave either out. Every amount, location and company goes into the statement as a
bound value.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, Numeric, Text, and_, any_, case, cast, func, literal
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.sql.elements import CollectionAggregate

from job_board.job_search.places import near_an_office, would_move_for
from job_board.leads.weights import LeadWeights
from job_board.models import JobNotes, Posting, Score
from job_board.profiles.sections import DAYS_ON_SITE, Pay, Places
from job_board.scoring.model import MIN_SCORE

Mark = ColumnElement[Decimal]


def _mark(value: str) -> Mark:
    return literal(Decimal(value), Numeric)


RATED_LOWEST = _mark("0")  # a whole rank, not one part's mark

# Fit.
# Of a job that neither the app nor the person has judged. A score rather than a mark, so that the
# job is exactly level with one that scored 3: a mark of 0.5 would skip the division that rounds.
MIDDLE_SCORE = 3

# Newness.
HALVES_EVERY_DAYS = 14
UNDATED = _mark("0.35")

# Pay.
AT_THE_ASK = _mark("1")
ABOVE_THE_FLOOR = _mark("0.5")
AT_THE_FLOOR = _mark("0")
PAY_UNKNOWN = _mark("0.4")

# Place. The first three are where an office starts, before its days.
NEAR_A_NAMED_CITY = _mark("0.8")
WOULD_MOVE = _mark("0.4")
ELSEWHERE = _mark("0.2")
LOST_A_DAY = _mark("0.05")
HYBRID_DAYS = 3  # when a hybrid posting does not say how many
REMOTE = _mark("1")
PLACE_UNKNOWN = _mark("0.5")

# The job board's own word before what the model read in the description. The page shows this
# too, so a lead is ranked by the workplace it shows.
WORKPLACE: ColumnElement[str | None] = func.coalesce(Posting.workplace, Score.workplace)

# The most a posting says it pays, or the least when it names no most.
STATED_PAY: ColumnElement[int | None] = func.coalesce(Score.posted_pay_high, Score.posted_pay_low)

# The same, or else what the person noted that it pays.
TOP_PAY: ColumnElement[int | None] = func.coalesce(
    STATED_PAY, JobNotes.posted_pay_high, JobNotes.posted_pay_low
)

# From 1 to 5, or null when neither the app nor the person has said.
SCORE_OR_OWN_FIT: ColumnElement[int | None] = func.coalesce(Score.score, JobNotes.own_fit)


def _fit() -> Mark:
    return func.coalesce(
        cast(Score.fit, Numeric) / 100,
        (cast(func.coalesce(SCORE_OR_OWN_FIT, MIDDLE_SCORE), Numeric) - 1) / 4,
    )


def _newness(now: datetime) -> Mark:
    # In whole days, so a posting keeps its mark through a day and two of one day tie exactly.
    # Numeric throughout: a double this small would be an error in PostgreSQL, not 0.
    seconds = func.extract("epoch", literal(now) - Posting.first_published_at)
    days = func.greatest(func.floor(seconds / 86_400), 0)
    return case(
        (Posting.first_published_at.is_(None), UNDATED),
        else_=func.power(_mark("0.5"), cast(days, Numeric) / HALVES_EVERY_DAYS),
    )


def _pay(wanted: Pay | None) -> Mark:
    if wanted is None:
        return PAY_UNKNOWN
    top = TOP_PAY
    return case(
        (top.is_(None), PAY_UNKNOWN),
        # The ask before the floor, so one that equals the floor earns it all.
        (top >= wanted.ask_usd, AT_THE_ASK),
        (top > wanted.floor_usd, ABOVE_THE_FLOOR),
        else_=AT_THE_FLOOR,
    )


@dataclass(frozen=True)
class PlacesRead:
    """A person's answer about places, and what of their leads it reaches, none of it in its
    repr, so no log or error says where a person lives.
    """

    answer: Places = field(repr=False)
    near: list[str] = field(repr=False)  # the locations in or around a city they named
    move_for: list[str] = field(repr=False)  # the companies they would move for


def places_read(answer: Places, locations: Iterable[str], companies: Iterable[str]) -> PlacesRead:
    return PlacesRead(
        answer,
        near=near_an_office(answer, locations),
        move_for=would_move_for(answer, companies),
    )


def _any_of(values: list[str]) -> CollectionAggregate[bool]:
    # One bound array, so a long list meets no limit on bound values.
    return any_(literal(values, ARRAY(Text)))


def _would_move(places: PlacesRead) -> ColumnElement[bool]:
    if places.answer.will_relocate:
        return literal(True)
    return Posting.company == _any_of(places.move_for)


def _place(places: PlacesRead | None) -> Mark:
    if places is None:
        return PLACE_UNKNOWN
    start = case(
        (Posting.location == _any_of(places.near), NEAR_A_NAMED_CITY),
        (_would_move(places), WOULD_MOVE),
        else_=ELSEWHERE,
    )
    days = func.coalesce(
        Score.office_days,
        JobNotes.office_days,
        case((WORKPLACE == "hybrid", HYBRID_DAYS), else_=DAYS_ON_SITE),
    )
    stated = func.coalesce(Posting.location.regexp_match(r"\S"), False)
    return case(
        (WORKPLACE == "remote", REMOTE if places.answer.remote_ok else PLACE_UNKNOWN),
        (
            and_(WORKPLACE.is_not(None), stated),
            # Five days somewhere else would come to less than nothing.
            func.greatest(start - LOST_A_DAY * days, 0),
        ),
        else_=PLACE_UNKNOWN,
    )


def lead_rank(
    weights: LeadWeights, *, pay: Pay | None, places: PlacesRead | None, now: datetime
) -> Mark:
    """From 0 to 100, not rounded."""
    weighed = (
        weights.fit * _fit()
        + weights.newness * _newness(now)
        + weights.pay * _pay(pay)
        + weights.place * _place(places)
    )
    # The score, not the fit, so it holds when the model's two numbers disagree.
    return case(
        (SCORE_OR_OWN_FIT == MIN_SCORE, RATED_LOWEST),
        else_=weighed * 100 / weights.total,
    )
