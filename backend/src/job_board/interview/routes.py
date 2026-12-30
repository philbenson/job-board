"""``/interview``: start, answer, retry, read and remove the signed-in person's interview.

Invariant: one run at a time per person. Each route that starts a run first
takes the interview's claim, in one statement that yields to a live run, and
commits it before the run begins; the run releases it.

Invariant: whether an interview may be answered or retried is read from its row
and its thread's saved steps together (``status_of``), so an answer is sent
only to a thread paused at ``ask`` whose last run did not fail. An answer names
the step of the question its sender saw, as the read gave it, and the claim is
taken only while the last saved step is still that one. A page left open, or a
second one, answers a question answered since with a refusal, not a turn. A
retry names no step: it brings no words of the person's that could be put to
another question.

Nothing here logs or answers the resume, an answer or a reply except as the
conversation's entries, which only the person reads.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, model_validator
from pydantic_core import PydanticCustomError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.interview.answer_text import MAX_ANSWER_LENGTH, checked_answer
from job_board.interview.answers import (
    Found,
    Interview,
    found_interview,
    interview_answer,
    status_of,
)
from job_board.interview.claims import claim, live_claim, unclaimed
from job_board.interview.graph import InterviewGraph, InterviewState, start_input
from job_board.interview.runs import InterviewServices, Turn, run_interview
from job_board.marks.passes import passed_lately
from job_board.model_runs.one_run import ChatModelFactory
from job_board.model_runs.readiness import readiness
from job_board.model_runs.tasks import ModelRuns, model_runs
from job_board.models import InterviewRow, Person
from job_board.profiles.profile import profile_of
from job_board.providers.named import ANY_NAME
from job_board.settings import Settings
from job_board.text.length_limits import LONGEST_TAKEN, Published
from job_board.web.request_state import get_session, get_settings
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person
from job_board.web.text_refused import TextRefused
from job_board.web.writes_after_deletion import DATA_DELETED

NO_INTERVIEW = "No interview started."
ALREADY_STARTED = "Your interview has already started."
NO_WORKING_KEY = f"The interview needs a working {ANY_NAME} key saved first."
NO_CHECKED_TEXT = "The interview needs your resume's text checked first."
RUNNING = "The interview is taking its turn; wait for it to finish."
CHANGED = "The interview has changed since it was read. Try again."
NOT_WAITING = "The interview is not waiting on an answer."
PAGE_TOO_OLD = (
    "This page is older than the service, so your answer was not sent. "
    "Copy it, reload the page and send it again."
)
NOT_FAILED = "The interview has not failed, so there is nothing to retry."

NO_INTERVIEW_ANSWER: dict[int | str, dict[str, Any]] = {
    404: {"model": Refused, "description": NO_INTERVIEW},
}

router = APIRouter()


class AnswerToSend(BaseModel):
    """An answer, and the step of the question it answers, as the interview was read."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, Published(checked_answer, LONGEST_TAKEN, MAX_ANSWER_LENGTH)]
    step: str

    @model_validator(mode="before")
    @classmethod
    def from_a_page_that_names_its_step(cls, body: Any) -> Any:
        """Tells a page loaded from an older service, which names no step, what to do.

        That page shows this sentence and keeps the answer in its box.
        """
        if isinstance(body, dict) and "step" not in body:
            raise PydanticCustomError("page_too_old", PAGE_TOO_OLD)
        return body


def interview_model_factory() -> ChatModelFactory | None:
    """None, for the model of each key's own provider; the tests put a scripted one here."""
    return None


def interview_graph(request: Request) -> InterviewGraph:
    built: InterviewGraph = request.app.state.interview_graph
    return built


def run_services(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    graph: Annotated[InterviewGraph, Depends(interview_graph)],
    model_factory: Annotated[ChatModelFactory | None, Depends(interview_model_factory)],
) -> InterviewServices:
    return InterviewServices(
        graph=graph,
        saver=request.app.state.interview_saver,
        sessionmaker=request.app.state.sessionmaker,
        service_key=settings.model_key_encryption_key.get_secret_value(),
        model_factory=model_factory,
    )


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _no_interview() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_INTERVIEW)


async def _found(session: AsyncSession, graph: InterviewGraph, person_id: int) -> Found:
    found = await found_interview(session, graph, person_id)
    if found is None:
        raise _no_interview()
    if found.running:
        raise _conflict(RUNNING)
    return found


async def _from_the_start(
    session: AsyncSession, person_id: int, resume_text: str
) -> InterviewState:
    """What an interview opens with: the resume, the profile and the latest passes, as they are.

    Read through the request's own session, which holds a connection by now: requests
    that each waited for a second one could between them hold every one there is.
    """
    shown = (await profile_of(session, person_id)).model_dump_json()
    return start_input(resume_text, shown, await passed_lately(session, person_id))


async def _claimed_run(
    session: AsyncSession,
    runs: ModelRuns,
    services: InterviewServices,
    turn: Turn,
    found: Found,
) -> None:
    """Takes the claim for ``turn`` and starts its run.

    It refuses while a live run holds the claim, and when the interview has
    moved on from the step ``found`` read.
    """
    if not await claim(session, turn.person_id, turn.run_id, found.step):
        held = await session.scalar(
            select(live_claim()).where(InterviewRow.person_id == turn.person_id)
        )
        if held is None:
            raise _no_interview()
        raise _conflict(RUNNING if held else CHANGED)
    await session.commit()
    runs.start(run_interview(services, turn))


def _new_run_id() -> str:
    return str(uuid.uuid4())


@router.get("/interview", responses={**SIGN_IN_REQUIRED})
async def read_interview(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    graph: Annotated[InterviewGraph, Depends(interview_graph)],
) -> Interview:
    found = await found_interview(session, graph, person.id)
    ready = await readiness(session, person.id)
    return interview_answer(found, ready.missing)


@router.post(
    "/interview",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **SIGN_IN_REQUIRED,
        409: {
            "model": Refused,
            "description": f"{DATA_DELETED}, or the interview has already started, or a start "
            "still needs a working key or the resume's checked text",
        },
    },
)
async def start_interview(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    services: Annotated[InterviewServices, Depends(run_services)],
    runs: Annotated[ModelRuns, Depends(model_runs)],
) -> Interview:
    """Starts the interview, whose run asks the first question; read it to see the run end."""
    ready = await readiness(session, person.id)
    key, resume_text = ready.key, ready.resume_text
    if key is None:
        raise _conflict(NO_WORKING_KEY)
    if resume_text is None:
        raise _conflict(NO_CHECKED_TEXT)
    graph_input = await _from_the_start(session, person.id, resume_text)
    turn = Turn(person.id, _new_run_id(), str(uuid.uuid4()), key, graph_input)
    # Made with its claim taken, in the one statement, so of two starts at once
    # one makes the interview and the other finds it.
    made = await session.scalar(
        insert(InterviewRow)
        .values(
            person_id=person.id,
            thread_id=turn.thread_id,
            run_id=turn.run_id,
            running_since=func.now(),
        )
        .on_conflict_do_nothing()
        .returning(InterviewRow.person_id)
    )
    if made is None:
        raise _conflict(ALREADY_STARTED)
    await session.commit()
    runs.start(run_interview(services, turn))
    return interview_answer(None, [], started=True)


# The declared 422 replaces FastAPI's validation 422 in the API description,
# with the shape the app's one validation answer gives.
@router.post(
    "/interview/answer",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **SIGN_IN_REQUIRED,
        **NO_INTERVIEW_ANSWER,
        409: {
            "model": Refused,
            "description": "The interview is not waiting on an answer, has changed since it "
            "was read, or has no working key",
        },
        422: {
            "model": TextRefused,
            "description": "The answer breaks one of its rules, or the body is of another shape",
        },
    },
)
async def answer_interview(
    body: AnswerToSend,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    services: Annotated[InterviewServices, Depends(run_services)],
    runs: Annotated[ModelRuns, Depends(model_runs)],
) -> Interview:
    """Sends the answer to the question the interview waits on; its run asks the next."""
    found = await _found(session, services.graph, person.id)
    if status_of(found)[0] != "waiting":
        raise _conflict(NOT_WAITING)
    if body.step != found.step:
        raise _conflict(CHANGED)
    ready = await readiness(session, person.id)
    if ready.key is None:
        raise _conflict(NO_WORKING_KEY)
    resume: Command[str] = Command(resume=body.text)
    turn = Turn(person.id, _new_run_id(), found.thread_id, ready.key, resume)
    await _claimed_run(session, runs, services, turn, found)
    return interview_answer(found, ready.missing, started=True)


@router.post(
    "/interview/retry",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **SIGN_IN_REQUIRED,
        **NO_INTERVIEW_ANSWER,
        409: {
            "model": Refused,
            "description": "The interview has not failed or has changed since it was read, "
            "or a retry still needs a working key or the resume's checked text",
        },
    },
)
async def retry_interview(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    services: Annotated[InterviewServices, Depends(run_services)],
    runs: Annotated[ModelRuns, Depends(model_runs)],
) -> Interview:
    """Runs a failed interview again from its last saved step, asking the model again."""
    found = await _found(session, services.graph, person.id)
    if status_of(found)[0] != "failed":
        raise _conflict(NOT_FAILED)
    ready = await readiness(session, person.id)
    if ready.key is None:
        raise _conflict(NO_WORKING_KEY)
    graph_input: InterviewState | None = None
    if found.snapshot.created_at is None:
        # The run failed before it saved a step, so there is nothing to go on
        # from: the interview starts afresh, from the text as checked now.
        if ready.resume_text is None:
            raise _conflict(NO_CHECKED_TEXT)
        graph_input = await _from_the_start(session, person.id, ready.resume_text)
    turn = Turn(person.id, _new_run_id(), found.thread_id, ready.key, graph_input)
    await _claimed_run(session, runs, services, turn, found)
    return interview_answer(found, ready.missing, started=True)


@router.delete(
    "/interview",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        **NO_INTERVIEW_ANSWER,
        409: {"model": Refused, "description": RUNNING},
    },
)
async def remove_interview(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Removes the interview and every step saved of it, unless a live run holds it."""
    removed = await session.scalar(
        delete(InterviewRow)
        .where(InterviewRow.person_id == person.id, unclaimed())
        .returning(InterviewRow.person_id)
    )
    if removed is None:
        held = await session.scalar(
            select(InterviewRow.person_id).where(InterviewRow.person_id == person.id)
        )
        raise _no_interview() if held is None else _conflict(RUNNING)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
