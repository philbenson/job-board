"""``/lead-weights``: how much each part of a lead's rank counts for the signed-in person.

Invariant: a person who has saved no weights has the defaults, and nothing is
written for them, so a change to the defaults reaches them. Every save
replaces all four.

Invariant: the weights change only the order of the person's own leads. No
saved rating changes, and nothing is asked of a model.
"""

from typing import Annotated, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import LeadWeightsRow, Person
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

MAX_WEIGHT = 100
Weight = Annotated[int, Field(ge=0, le=MAX_WEIGHT)]


class LeadWeights(BaseModel):
    """How much each part counts, as whole numbers from 0 to 100, not all of them 0.

    They need not add to 100: a part's share is its weight over their sum.
    """

    # Strict, so "35", 35.0 and true are refused where a whole number is wanted.
    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)

    fit: Weight = Field(description="How well the posting fits the person's profile.")
    newness: Weight = Field(description="How recently the posting was first published.")
    pay: Weight = Field(description="The posted pay against the person's floor and ask.")
    place: Weight = Field(
        description=(
            "Remote work, or an office in or around a city the person named and few days in it. "
            "Nearness is judged from a list of cities and their areas, not by distance."
        )
    )

    @model_validator(mode="after")
    def _not_all_zero(self) -> Self:
        if self.total == 0:
            raise PydanticCustomError("weights_all_zero", "Give at least one part a weight above 0")
        return self

    @property
    def total(self) -> int:
        return self.fit + self.newness + self.pay + self.place


DEFAULT_WEIGHTS = LeadWeights(fit=35, newness=25, pay=15, place=15)


class LeadWeightsAnswer(BaseModel):
    """The weights the person's leads are ranked by, and the defaults to go back to."""

    weights: LeadWeights
    defaults: LeadWeights


SignedIn = Annotated[Person, Depends(current_person)]
Database = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()


async def weights_of(session: AsyncSession, person_id: int) -> LeadWeights:
    """The person's own weights, or the defaults when they have saved none."""
    row = await session.scalar(select(LeadWeightsRow).where(LeadWeightsRow.person_id == person_id))
    return DEFAULT_WEIGHTS if row is None else LeadWeights.model_validate(row)


@router.get("/lead-weights", responses=SIGN_IN_REQUIRED)
async def read_lead_weights(person: SignedIn, session: Database) -> LeadWeightsAnswer:
    """The signed-in person's weights, the defaults before their first save."""
    return LeadWeightsAnswer(weights=await weights_of(session, person.id), defaults=DEFAULT_WEIGHTS)


@router.put("/lead-weights", responses=SIGN_IN_REQUIRED)
async def save_lead_weights(
    body: LeadWeights, person: SignedIn, session: Database
) -> LeadWeightsAnswer:
    """Replaces the signed-in person's four weights and answers them as stored."""
    weights = body.model_dump()
    await session.execute(
        insert(LeadWeightsRow)
        .values(person_id=person.id, **weights)
        .on_conflict_do_update(
            index_elements=[LeadWeightsRow.person_id],
            set_={**weights, "updated_at": func.now()},
        )
    )
    await session.commit()
    return LeadWeightsAnswer(weights=body, defaults=DEFAULT_WEIGHTS)
