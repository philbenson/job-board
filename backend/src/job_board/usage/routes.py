"""``GET /usage``: what the signed-in person's own model key was used for lately.

Invariant: every cost here is an estimate, worked out from the counts and the
prices in ``prices``. It is not what the person is billed: the counts leave out
whatever else uses the key, and requests that were paid for but never answered.

Invariant: money is rounded once, here, to whole cents. The total is the rounded
sum of the exact costs, so it can differ by a cent or so from the sum of the
lines.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Row, Select, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import ModelUsage, Person
from job_board.providers.named import PROVIDERS
from job_board.table_codes import Purpose
from job_board.usage.counting import TODAY
from job_board.usage.prices import cost_in_cents
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

DAYS = 30  # about as long as the month a key's spending limit is set for

Count = Annotated[int, Field(ge=0)]
Cents = Annotated[
    int, Field(ge=0, description="US cents, an estimate. 0 stands for less than one cent.")
]


class UsageLine(BaseModel):
    """What the requests for one purpose to one model came to. A token is in one count alone."""

    purpose: Purpose
    model: str
    calls: Count = Field(description="Requests whose reply said what it came to.")
    input_tokens: Count = Field(description="Read by the model at its full price.")
    cache_read_tokens: Count = Field(description="Read again from what an earlier request kept.")
    cache_write_tokens: Count = Field(description="Read, and kept for the requests after it.")
    output_tokens: Count = Field(description="Written by the model, its thinking among them.")
    estimated_cents: Cents | None = Field(
        description="Null for a model whose price is not known here."
    )


class PricedBy(BaseModel):
    """A provider whose published prices some of the costs were worked out from."""

    name: str
    prices_read_on: date
    usage_page: str = Field(description="Where it shows a person what it counted itself.")


class UsageAnswer(BaseModel):
    """What the person's key was used for in the last days, the most costly first."""

    days: int = Field(description="How many days the lines cover, today among them, in UTC.")
    lines: list[UsageLine]
    estimated_cents: Cents | None = Field(
        description="The costs that are known, added up. Null when none is."
    )
    some_costs_missing: bool = Field(description="Whether a line has no estimated cost.")
    priced_by: list[PricedBy]
    counted_since: date | None = Field(
        description="The first day anything was counted for the person, in UTC, or null."
    )


SignedIn = Annotated[Person, Depends(current_person)]
Database = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()


@router.get("/usage", responses=SIGN_IN_REQUIRED)
async def read_usage(person: SignedIn, session: Database) -> UsageAnswer:
    """What the signed-in person's key was used for in the last 30 days, and about its cost."""
    counted = [(row, _exact_cents(row)) for row in await session.execute(_late_counts(person.id))]
    counted.sort(key=lambda line: (line[1] is None, -(line[1] or 0)))
    known = [cents for _, cents in counted if cents is not None]
    models = {row.model for row, _ in counted}
    return UsageAnswer(
        days=DAYS,
        lines=[
            UsageLine(
                **row._mapping, estimated_cents=None if cents is None else _whole_cents(cents)
            )
            for row, cents in counted
        ],
        estimated_cents=_whole_cents(sum(known, Decimal(0))) if known else None,
        some_costs_missing=len(known) < len(counted),
        priced_by=[
            PricedBy(
                name=provider.name,
                prices_read_on=provider.prices_read_on,
                usage_page=provider.usage_page.address,
            )
            for provider in PROVIDERS.values()
            if models & provider.prices.keys()
        ],
        counted_since=await session.scalar(
            select(func.min(ModelUsage.day)).where(ModelUsage.person_id == person.id)
        ),
    )


def _late_counts(person_id: int) -> Select[*tuple[Any, ...]]:
    """The person's own counts over the last DAYS days, one row for each purpose and model."""
    kinds = (
        ModelUsage.calls,
        ModelUsage.input_tokens,
        ModelUsage.cache_read_tokens,
        ModelUsage.cache_write_tokens,
        ModelUsage.output_tokens,
    )
    return (
        select(
            ModelUsage.purpose,
            ModelUsage.model,
            *(cast(func.sum(kind), BigInteger).label(kind.key) for kind in kinds),
        )
        .where(ModelUsage.person_id == person_id, ModelUsage.day > TODAY - DAYS)
        .group_by(ModelUsage.purpose, ModelUsage.model)
        .order_by(ModelUsage.purpose, ModelUsage.model)  # for those that cost the same
    )


def _exact_cents(row: Row[*tuple[Any, ...]]) -> Decimal | None:
    return cost_in_cents(
        row.model,
        plain=row.input_tokens,
        cache_read=row.cache_read_tokens,
        cache_write=row.cache_write_tokens,
        output=row.output_tokens,
    )


def _whole_cents(cents: Decimal) -> int:
    """To the nearest cent, and never up to the first: less than one is told as 0."""
    return 0 if cents < 1 else int(cents.quantize(Decimal(1), rounding=ROUND_HALF_UP))
