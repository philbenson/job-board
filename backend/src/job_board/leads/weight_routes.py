"""``/lead-weights``: how much each part of a lead's rank counts for the signed-in person.

Every save replaces all four weights.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.leads.weights import DEFAULT_WEIGHTS, LeadWeights, weights_of
from job_board.models import LeadWeightsRow, Person
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person


class LeadWeightsAnswer(BaseModel):
    """The weights the person's leads are ranked by, and the defaults to go back to."""

    weights: LeadWeights
    defaults: LeadWeights


SignedIn = Annotated[Person, Depends(current_person)]
Database = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()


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
