"""``GET /model-providers``: whose keys a person can save, where to get one, and about its cost."""

from dataclasses import fields
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from job_board.briefs.limits import BRIEFS_A_DAY
from job_board.models import Person
from job_board.provider_choice.cost_estimates import Estimates, estimates
from job_board.providers.named import PROVIDERS
from job_board.providers.provider import Provider
from job_board.questions.limits import QUESTIONS_A_DAY
from job_board.scoring.daily_limit import DAILY_LIMIT
from job_board.table_codes import ProviderCode
from job_board.tailoring.limits import RESUMES_A_DAY
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, current_person

Cents = Annotated[int, Field(ge=0, description="US cents, an estimate.")]


class ProvidersPage(BaseModel):
    """A page of the provider's own."""

    name: str
    address: str


class LikelyCosts(BaseModel):
    """What each is likely to be billed to a person's key: see ``usage.estimates``."""

    hundred_ratings: Cents
    interview: Cents
    question: Cents = Field(description="US cents, an estimate, as most questions are.")
    longest_question: Cents
    brief: Cents = Field(description="US cents, an estimate, as most briefs are.")
    longest_brief: Cents
    tailored_resume: Cents = Field(
        description="US cents, an estimate, as most tailored resumes are."
    )
    longest_tailored_resume: Cents
    longest_day: Cents = Field(
        description="US cents, an estimate of a day's ratings with everything at its longest."
    )


class ProviderToChoose(BaseModel):
    code: ProviderCode
    name: str
    model: str = Field(description="The one model asked for everything, as its own page calls it.")
    not_permitted_advice: str = Field(
        description="What it may mean by refusing a key the model, and what to do about it. "
        "Empty where another key is the answer."
    )
    keys_page: ProvidersPage
    turn_off_page: ProvidersPage
    limits_page: ProvidersPage
    usage_page: ProvidersPage
    prices_page: ProvidersPage
    prices_read_on: date
    costs: LikelyCosts


class ProvidersToChoose(BaseModel):
    """The providers in the order a person is shown them, and the most a day can ask of one."""

    providers: list[ProviderToChoose]
    ratings_a_day: int
    questions_a_day: int
    briefs_a_day: int
    tailored_resumes_a_day: int


router = APIRouter()


@router.get("/model-providers", responses=SIGN_IN_REQUIRED)
async def read_model_providers(
    _person: Annotated[Person, Depends(current_person)],
) -> ProvidersToChoose:
    """The providers a person can save a key of, and about what a key of each would cost."""
    return ProvidersToChoose(
        providers=[_to_choose(provider) for provider in PROVIDERS.values()],
        ratings_a_day=DAILY_LIMIT,
        questions_a_day=QUESTIONS_A_DAY,
        briefs_a_day=BRIEFS_A_DAY,
        tailored_resumes_a_day=RESUMES_A_DAY,
    )


def _to_choose(provider: Provider) -> ProviderToChoose:
    def page(name: str) -> ProvidersPage:
        return ProvidersPage.model_validate(getattr(provider, name), from_attributes=True)

    costs = estimates(provider)
    return ProviderToChoose(
        code=provider.code,
        name=provider.name,
        model=provider.model_name,
        not_permitted_advice=provider.not_permitted_advice,
        keys_page=page("keys_page"),
        turn_off_page=page("turn_off_page"),
        limits_page=page("limits_page"),
        usage_page=page("usage_page"),
        prices_page=page("prices_page"),
        prices_read_on=provider.prices_read_on,
        costs=LikelyCosts(
            **{kind.name: _whole_cents(getattr(costs, kind.name)) for kind in fields(Estimates)}
        ),
    )


def _whole_cents(cents: Decimal) -> int:
    return int(cents.quantize(Decimal(1), rounding=ROUND_HALF_UP))
