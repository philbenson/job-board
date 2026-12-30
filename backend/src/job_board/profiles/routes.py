"""``/profile``: the signed-in person's profile, read whole and saved a section at a time.

Invariant: a person reads and changes only their own profile. Every route names
the signed-in person.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Person
from job_board.profiles.profile import Profile, profile_of, save_section
from job_board.profiles.sections import (
    Companies,
    DealBreakers,
    Gaps,
    OwnRules,
    Pay,
    Places,
    Skills,
    TargetTitles,
    TitleRange,
)
from job_board.web.request_state import get_session
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

SignedIn = Annotated[Person, Depends(current_person)]
Database = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()

# Without a valid sign-in, a request whose body is well-formed JSON, of any
# shape, gets the one 401, before its body is checked against the model. A
# body that is not JSON at all is refused first, with the app's 422, because
# FastAPI decodes the body before any dependency runs; that answer names the
# decoding error and where it is, and says nothing of the person or the token.


@router.get("/profile", responses=SIGN_IN_REQUIRED)
async def read_profile(person: SignedIn, session: Database) -> Profile:
    """The signed-in person's profile; an empty one, written nowhere, before their first save."""
    return await profile_of(session, person.id)


@router.put("/profile/target-titles", responses=SIGN_IN_REQUIRED)
async def save_target_titles(body: TargetTitles, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's target titles and answers the profile as stored."""
    return await save_section(session, person.id, "target_titles", body.titles)


@router.put("/profile/title-range", responses=SIGN_IN_REQUIRED)
async def save_title_range(body: TitleRange, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's title range and answers the profile as stored."""
    return await save_section(session, person.id, "title_range", body.model_dump(mode="json"))


@router.put("/profile/places", responses=SIGN_IN_REQUIRED)
async def save_places(body: Places, person: SignedIn, session: Database) -> Profile:
    """Replaces where the signed-in person will work and answers the profile as stored."""
    return await save_section(session, person.id, "places", body.model_dump(mode="json"))


@router.put("/profile/pay", responses=SIGN_IN_REQUIRED)
async def save_pay(body: Pay, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's pay and answers the profile as stored."""
    return await save_section(session, person.id, "pay", body.model_dump(mode="json"))


@router.put("/profile/skills", responses=SIGN_IN_REQUIRED)
async def save_skills(body: Skills, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's skills and answers the profile as stored."""
    return await save_section(session, person.id, "skills", body.model_dump(mode="json"))


@router.put("/profile/gaps", responses=SIGN_IN_REQUIRED)
async def save_gaps(body: Gaps, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's gaps and trade-offs and answers the profile as stored."""
    return await save_section(session, person.id, "gaps", body.model_dump(mode="json"))


@router.put("/profile/deal-breakers", responses=SIGN_IN_REQUIRED)
async def save_deal_breakers(body: DealBreakers, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's deal-breakers and answers the profile as stored."""
    return await save_section(session, person.id, "deal_breakers", body.model_dump(mode="json"))


@router.put("/profile/companies", responses=SIGN_IN_REQUIRED)
async def save_companies(body: Companies, person: SignedIn, session: Database) -> Profile:
    """Replaces the companies the signed-in person watches and answers the profile as stored."""
    return await save_section(session, person.id, "companies", body.model_dump(mode="json"))


@router.put("/profile/own-rules", responses=SIGN_IN_REQUIRED)
async def save_own_rules(body: OwnRules, person: SignedIn, session: Database) -> Profile:
    """Replaces the signed-in person's own rules and answers the profile as stored."""
    return await save_section(session, person.id, "own_rules", body.model_dump(mode="json"))
