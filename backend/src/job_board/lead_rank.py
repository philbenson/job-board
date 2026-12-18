"""The rank of a lead, out of 100, as one expression PostgreSQL works out.

Four parts each give a mark from 0 to 1, and the rank is their weighted sum
over the sum of the person's weights, times 100. So full marks give 100
whatever the weights add to. A part that cannot be known gets a fixed middle
mark instead of dropping out, so a posting that says little stays comparable
with one that says a lot. A job rated 1 always comes last: its rank is 0,
whatever its parts would give, because 1 is what a deal-breaker or an earlier
application scores, and no pay or newness makes up for either.

- Fit: the rating's fit out of 100, or its 1 to 5 score for a rating made
  before the fit was asked for.
- Newness: halves every 14 days from the day the posting was first published.
- Pay: the top of the posted range against the person's floor and ask.
- Place: whether the work is remote, or else whether the office is in a city
  the person named, less a little for each day a week in it.

Nearness is judged by the city's name alone, without the metropolitan areas a
person's search reads (see ``job_board.searches.places``). That misses a suburb
or the next town over, another spelling or a short form of the name, and it
takes two cities of one name, or a longer name that holds the shorter one as a
whole word, for the same place.

A lead may show an open posting while its rating was read from another copy of
the same job, closed or gone stale since (see ``job_board.duplicates``). Then
the newness, the location, the company and the workplace the job board gives
come from the open posting shown, and the fit, the posted pay, the office days
and the workplace used when the board gives none come from the rating, so from
the copy it read.

Every amount, city and company comes from the person's own profile and goes in
as a bound value.
"""

import re
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, Numeric, and_, case, cast, func, literal

from job_board.lead_weights import LeadWeights
from job_board.models import Posting, Score
from job_board.profile_sections import DAYS_ON_SITE, Pay, Places
from job_board.scoring.model import MIN_SCORE

Mark = ColumnElement[Decimal]


def _mark(value: str) -> Mark:
    return literal(Decimal(value), Numeric)


RATED_LOWEST = _mark("0")  # a whole rank, not one part's mark

# Newness.
HALVES_EVERY_DAYS = 14
UNDATED = _mark("0.35")

# Pay.
AT_THE_ASK = _mark("1")
ABOVE_THE_FLOOR = _mark("0.5")
AT_THE_FLOOR = _mark("0")
PAY_UNKNOWN = _mark("0.4")

# Place. The first three are where an office starts, before its days.
IN_A_NAMED_CITY = _mark("0.8")
WOULD_MOVE = _mark("0.4")
ELSEWHERE = _mark("0.2")
LOST_A_DAY = _mark("0.05")
HYBRID_DAYS = 3  # when a hybrid posting does not say how many
REMOTE = _mark("1")
PLACE_UNKNOWN = _mark("0.5")

# The job board's own word before what the model read in the description. The
# rank and the page both use this, so a lead is ranked by the workplace it shows.
WORKPLACE: ColumnElement[str | None] = func.coalesce(Posting.workplace, Score.workplace)


def _fit() -> Mark:
    return func.coalesce(
        cast(Score.fit, Numeric) / 100,
        (cast(Score.score, Numeric) - 1) / 4,
    )


def _newness(now: datetime) -> Mark:
    # In whole days, so a posting keeps its mark through a day and two of one
    # day tie exactly. Numeric throughout: a double this small would be an
    # error in PostgreSQL, not 0.
    seconds = func.extract("epoch", literal(now) - Posting.first_published_at)
    days = func.greatest(func.floor(seconds / 86_400), 0)
    return case(
        (Posting.first_published_at.is_(None), UNDATED),
        else_=func.power(_mark("0.5"), cast(days, Numeric) / HALVES_EVERY_DAYS),
    )


def _pay(wanted: Pay | None) -> Mark:
    if wanted is None:
        return PAY_UNKNOWN
    top = func.coalesce(Score.posted_pay_high, Score.posted_pay_low)
    return case(
        (top.is_(None), PAY_UNKNOWN),
        # The ask before the floor, so one that equals the floor earns it all.
        (top >= wanted.ask_usd, AT_THE_ASK),
        (top > wanted.floor_usd, ABOVE_THE_FLOOR),
        else_=AT_THE_FLOOR,
    )


def _names_a_city(cities: Sequence[str]) -> ColumnElement[bool]:
    """Whether the posting's location holds one of the cities, as whole words in any case."""
    # Each word escaped, so a city is only ever text. Any run of spaces may
    # stand between two words.
    names = [r"\s+".join(re.escape(word) for word in city.split()) for city in cities]
    return Posting.location.regexp_match(rf"(?<!\w)(?:{'|'.join(names)})(?!\w)", flags="i")


def _would_move(places: Places) -> ColumnElement[bool]:
    if places.will_relocate:
        return literal(True)
    return func.lower(Posting.company).in_([company.lower() for company in places.relocate_for])


def _place(places: Places | None) -> Mark:
    if places is None:
        return PLACE_UNKNOWN
    start = case(
        *([(_names_a_city(cities), IN_A_NAMED_CITY)] if (cities := _cities(places)) else []),
        (_would_move(places), WOULD_MOVE),
        else_=ELSEWHERE,
    )
    days = func.coalesce(
        Score.office_days, case((WORKPLACE == "hybrid", HYBRID_DAYS), else_=DAYS_ON_SITE)
    )
    stated = func.coalesce(Posting.location.regexp_match(r"\S"), False)
    return case(
        (WORKPLACE == "remote", REMOTE if places.remote_ok else PLACE_UNKNOWN),
        (
            and_(WORKPLACE.is_not(None), stated),
            # Five days somewhere else would come to less than nothing.
            func.greatest(start - LOST_A_DAY * days, 0),
        ),
        else_=PLACE_UNKNOWN,
    )


def _cities(places: Places) -> list[str]:
    return [office.city for office in places.offices]


def lead_rank(
    weights: LeadWeights, *, pay: Pay | None, places: Places | None, now: datetime
) -> Mark:
    """A lead's rank from 0 to 100, not rounded, over ``postings`` joined to ``scores``."""
    weighed = (
        weights.fit * _fit()
        + weights.newness * _newness(now)
        + weights.pay * _pay(pay)
        + weights.place * _place(places)
    )
    # The score, not the fit, so it holds when the model's two numbers disagree.
    return case(
        (Score.score == MIN_SCORE, RATED_LOWEST),
        else_=weighed * 100 / weights.total,
    )
