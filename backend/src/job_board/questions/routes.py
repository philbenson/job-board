"""``/questions``: ask about one's own leads, and read the last question with its answer.

Invariant: a question is written down only once it may be asked: with a working
key, about no job but one rated for the person, with none of theirs still being
answered, and with one left of the day's. Its run starts once it is committed.

Nothing here logs a question or an answer, and a refusal quotes neither.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.interview.answer_text import checked_writing
from job_board.late_writes import DATA_DELETED
from job_board.model_runs import ModelRuns, model_runs
from job_board.models import Person
from job_board.on_request.refusals import Refusals, refused_as
from job_board.on_request.runs import ChatModelFactory, RunServices
from job_board.people import SIGN_IN_REQUIRED, Refused, current_person, get_settings
from job_board.providers.named import ANY_NAME
from job_board.questions.asking import Questions, questions_of, take_question
from job_board.questions.limits import MAX_QUESTION_LENGTH, QUESTIONS_A_DAY
from job_board.questions.runs import answer_question
from job_board.questions.tools import LARGEST_ID
from job_board.resumes.text_routes import TextRefused
from job_board.settings import Settings

NO_WORKING_KEY = f"A question needs a working {ANY_NAME} key saved first"
REFUSALS = Refusals(
    no_working_key=NO_WORKING_KEY,
    still_running="Your last question is still being answered; wait for it to finish",
    none_left=f"You have asked {QUESTIONS_A_DAY} questions in the last 24 hours, the most you "
    "can. You can ask the next in",
)

checked_question = checked_writing("a question", MAX_QUESTION_LENGTH)

router = APIRouter()


class QuestionToAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, AfterValidator(checked_question)]
    about: int | None = Field(
        default=None,
        ge=1,
        le=LARGEST_ID,
        description="The posting it is asked about, which must be rated for the person.",
    )


def question_model_factory() -> ChatModelFactory | None:
    """None, for the real model of the provider the key is of; the tests put a scripted one here."""
    return None


def question_services(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    model_factory: Annotated[ChatModelFactory | None, Depends(question_model_factory)],
) -> RunServices:
    return RunServices(
        sessionmaker=request.app.state.sessionmaker,
        service_key=settings.model_key_encryption_key.get_secret_value(),
        model_factory=model_factory,
    )


@router.post(
    "/questions",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **SIGN_IN_REQUIRED,
        404: {"model": Refused, "description": "The job it is about is not rated for the person"},
        409: {
            "model": Refused,
            "description": f"{DATA_DELETED}, or a question needs a working key, or their last "
            "question is still being answered",
        },
        422: {"model": TextRefused, "description": "The question breaks one of its rules"},
        429: {"model": Refused, "description": "As many questions as one person can ask in a day"},
    },
)
async def ask_question(
    to_ask: QuestionToAsk,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    services: Annotated[RunServices, Depends(question_services)],
    runs: Annotated[ModelRuns, Depends(model_runs)],
) -> Questions:
    """Asks a question, in place of the last one; read the latest to see it answered."""
    person_id = person.id
    with refused_as(REFUSALS):
        asked = await take_question(session, person_id, to_ask.question, to_ask.about)
    runs.start(answer_question(services, asked))
    return await questions_of(session, person_id)


@router.get("/questions/latest", responses=SIGN_IN_REQUIRED)
async def read_latest_question(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Questions:
    """The person's last question as it stands, and how many more they may ask."""
    return await questions_of(session, person.id)
