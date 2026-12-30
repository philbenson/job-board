"""``POST /leads/search``: the signed-in person's leads, a page at a time.

Asked by ``POST`` because what is looked for goes in the body: ``search_request.py``
says why, and what can be asked for. A person's searches wait for each other, by
``search_turns.py``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.leads.listing import Leads, leads_found
from job_board.leads.search_request import LeadSearch
from job_board.leads.search_turns import SearchTurns
from job_board.models import Person
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

router = APIRouter()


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
