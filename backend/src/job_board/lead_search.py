"""What a person asks of their own leads: which ones, in what order, and from where on.

The search is sent as a body and never in the address: servers on the way may
log an address, and seldom a body, and a place or a company says something of
the person. Everything in it goes into the statement as a bound value.

Invariant: a filter leaves out what it cannot judge. A posting with no date is
not among those published in the last week, and one that nowhere says where the
work is done is neither remote nor on site.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import (
    ColumnElement,
    SQLColumnExpression,
    Text,
    UnaryExpression,
    and_,
    any_,
    func,
    literal,
    or_,
)
from sqlalchemy.dialects.postgresql import ARRAY

from job_board.lead_rank import TOP_PAY, WORKPLACE
from job_board.models import Posting, Score
from job_board.profile_rules import checked_text
from job_board.scoring.model import Workplace
from job_board.searches.place_names import folded
from job_board.searches.places import FoundPlaces

LARGEST_OFFSET = 2**63 - 1  # PostgreSQL's own
MAX_PLACE_LENGTH = 100
MAX_COMPANY_LENGTH = 100
MAX_DAYS = 365

type Sort = Literal["best", "newest", "pay"]

Place = Annotated[str, AfterValidator(checked_text("a place", MAX_PLACE_LENGTH))]
Company = Annotated[str, AfterValidator(checked_text("a company", MAX_COMPANY_LENGTH))]


class LeadFilters(BaseModel):
    """Which of a person's leads are asked for, in what order, and from which on."""

    model_config = ConfigDict(extra="forbid")

    offset: int = Field(default=0, ge=0, le=LARGEST_OFFSET)
    workplaces: list[Workplace] = Field(
        default=[], max_length=3, description="Any of these; none asks for every one."
    )
    place: Place | None = Field(
        default=None,
        description=(
            "A city, which finds its suburbs too, a state, a country, or any whole words of the "
            "place as the job board writes it. New York and Washington are the cities: NY and WA "
            "are the states. Remote finds remote work, and beside a place the remote work there."
        ),
    )
    company: Company | None = Field(
        default=None,
        description="Any part of the company's name, with or without its accents and apostrophes.",
    )
    published_within_days: int | None = Field(default=None, ge=1, le=MAX_DAYS)
    sort: Sort = "best"


class LeadSearch(LeadFilters):
    """What to show of the person's leads. An empty body asks for the first page of them all."""

    by_company: bool = Field(
        default=False,
        description=(
            "Whether to keep each company's leads together, the company whose first lead "
            "stands highest first, so one with a starred lead before one without."
        ),
    )


def companies_named(typed: str, companies: Iterable[str]) -> list[str]:
    """Those of ``companies`` with ``typed`` in their name, read as the places are.

    A full stop or an apostrophe alone is none of any name.
    """
    part = folded(typed)
    return [company for company in companies if part and part in folded(company)]


def conditions(
    search: LeadFilters, places: FoundPlaces | None, companies: list[str] | None, now: datetime
) -> list[ColumnElement[bool]]:
    """What a lead must be, over ``postings`` joined to ``scores``.

    ``places`` are the locations that the place searched for names, and
    ``companies`` the companies that the name searched for does, each None when
    none was: see ``found_for`` in ``job_board.searches.places``, and
    ``companies_named``.
    """
    asked: list[ColumnElement[bool]] = []
    if search.workplaces:
        asked.append(WORKPLACE.in_(search.workplaces))
    if places is not None:
        at_the_place = _is_among(Posting.location, places.named)
        if places.if_remote:
            place_or_none = func.coalesce(Posting.location, "")
            remote_there = _is_among(place_or_none, places.if_remote)
            at_the_place = or_(at_the_place, and_(WORKPLACE == "remote", remote_there))
        asked.append(at_the_place)
    if companies is not None:
        asked.append(_is_among(Posting.company, companies))
    if search.published_within_days is not None:
        since = now - timedelta(days=search.published_within_days)
        asked.append(Posting.first_published_at >= since)
    return asked


def _is_among(name: SQLColumnExpression[Any], names: list[str]) -> ColumnElement[bool]:
    # One bound array, so a long list meets no limit on bound values.
    return name == any_(literal(names, ARRAY(Text)))


def order(
    sort: Sort, starred: ColumnElement[bool], rank: ColumnElement[Decimal]
) -> tuple[UnaryExpression[Any], ...]:
    """The starred leads, then the rest, each in the order asked for.

    Always total: its last key is the posting's id. Starred goes ahead of
    every other key, so a company with a starred lead goes ahead too.
    """
    newest = (
        Posting.first_published_at.desc().nulls_last(),
        Posting.first_seen_at.desc(),
        Posting.id.desc(),
    )
    if sort == "newest":
        return (starred.desc(), *newest)
    best = (rank.desc(), Score.score.desc(), *newest)
    if sort == "pay":
        return (starred.desc(), TOP_PAY.desc().nulls_last(), *best)
    return (starred.desc(), *best)
