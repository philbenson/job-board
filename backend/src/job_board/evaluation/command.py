"""``python -m job_board.evaluation``: interviews the made-up people and prints the marks.

Every run makes a database of its own on DATABASE_URL's server and drops it at
the end. It reads no table of the database that URL names, so no real person's
row can be read, marked or traced. That is what lets this command trace at all,
where the web service and the scoring command refuse to start.

A run kept in LangSmith needs LANGSMITH_API_KEY beside ANTHROPIC_API_KEY, read
like DATABASE_URL from the environment or a .env file in the working
directory; ``--without-langsmith`` needs no LangSmith key, sends LangSmith
nothing and traces nothing. Tracing is turned on in code for the interviews
alone, so the settings that trace a whole process are refused here too.

A person is interviewed at most once a run, however often the data set holds
them, and an interview that breaks leaves the next person's to go on. Once the
key itself fails, nobody else is interviewed. The marks got so far are printed
whatever ends the run, Ctrl-C included.

Exits 0 when every interview ended as an interview does, at the goodbye or at
the limit, whatever its marks; 1 when one failed or LangSmith did not take every
trace and mark; 2 when it refused to start.

``python -m job_board.evaluation ratings`` is the other measure: how far the
ratings agree with a person's own labels (``job_board.evaluation.ratings``). It
takes ANTHROPIC_API_KEY alone, opens no database, and has no way to LangSmith.
"""

import argparse
import asyncio
import logging
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date
from functools import partial

from langchain_core.language_models import BaseChatModel
from langsmith import Client
from langsmith.utils import LangSmithError
from pydantic import ValidationError
from sqlalchemy import create_engine, make_url

from job_board.environment_refusal import refused_settings
from job_board.evaluation.chooser import model_chooser
from job_board.evaluation.data_set import update_data_set
from job_board.evaluation.experiment import Measured, run_experiment
from job_board.evaluation.interview import as_row, interviews, marked
from job_board.evaluation.people import PEOPLE
from job_board.evaluation.player import Chooser
from job_board.evaluation.ratings.command import CannotStart, add_arguments, measure, planned
from job_board.evaluation.report import Case, report
from job_board.evaluation.run_database import NoDatabase, run_database
from job_board.evaluation.run_line import run_line
from job_board.evaluation.settings import (
    MEASURED,
    AnthropicSettings,
    EvaluationSettings,
    LangSmithRunSettings,
)
from job_board.interview.graph import INTERVIEW_MODEL_CALLS
from job_board.interview.model import EFFORT, InterviewModelFactory, interview_model
from job_board.interview.prompt import INSTRUCTIONS
from job_board.logging_setup import configure_logging
from job_board.models import Base
from job_board.scoring.model import ModelFactory, rating_model

EXIT_FINISHED = 0
EXIT_STOPPED = 1
EXIT_REFUSED = 2

DATABASE_PREFIX = "job_board_evaluation_"
DATA_SET = "Job board interviewer: made-up people"
DATA_SET_DESCRIPTION = (
    "Invented people to interview, written from the job board's source files at each run."
)

# The interviewer replies at most this often, and each question takes one more
# call to pick the person's answer.
MOST_CALLS_EACH = 2 * INTERVIEW_MODEL_CALLS
COST = (
    f"One run calls the model at most {MOST_CALLS_EACH * len(PEOPLE)} times: {len(PEOPLE)} people, "
    f"each up to {INTERVIEW_MODEL_CALLS} replies of the interviewer's, its own limit, and as many "
    "smaller calls to pick the person's answers. All are paid with ANTHROPIC_API_KEY."
)

log = logging.getLogger(__name__)


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m job_board.evaluation",
        description="Interviews the made-up people with the real interviewer, marks the profiles "
        "it saves, and keeps the run in LangSmith as an experiment. With the word ratings, "
        "measures the ratings instead.",
        epilog=COST,
    )
    parser.add_argument(
        "--without-langsmith",
        action="store_true",
        help="print the marks alone: no LangSmith key, data set or trace",
    )
    parts = parser.add_subparsers(dest="part", metavar="ratings")
    add_arguments(parts)
    return parser.parse_args(argv)


def _settings[S: AnthropicSettings](kind: type[S]) -> S | None:
    try:
        return kind()
    except ValidationError as error:  # its text never repeats a value: hide_input_in_errors
        for problem in error.errors():
            name = ".".join(str(part) for part in problem["loc"]).upper()
            log.error("refusing to start: %s: %s", name, problem["msg"])
        return None


def _kind(error: Exception) -> str:
    """All that is logged of an error, whose text can quote a request or what was said."""
    return type(error).__name__


def _make_tables(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()


@dataclass(frozen=True)
class _Opening:
    """A run's two models, each opened and closed in the event loop that asks it."""

    interviewer: AbstractAsyncContextManager[BaseChatModel]
    chooser: AbstractAsyncContextManager[Chooser]


class _KeyFailed(Exception):
    """The key failed earlier in the run, so another request on it would be refused too."""


async def _interview_everyone(
    database_url: str,
    opening: _Opening,
    client: Client | None,
    cases: list[Case],
) -> bool:
    """Interviews each person, adding their marks to ``cases``; True when an interview failed.

    One that breaks, for a reason no interview is meant to end for, adds none,
    and neither does anybody left when the key itself fails.
    """
    people = {person.slug: person for person in PEOPLE}
    failed = False
    key_failed = False
    begun: set[str] = set()
    measured: dict[str, Measured] = {}
    async with (
        opening.interviewer as interviewer,
        opening.chooser as choose,
        interviews(database_url) as made,
    ):

        async def measure(slug: str) -> Measured:
            nonlocal failed, key_failed
            # A data set can hold a person twice, but what a run may cost counts them once.
            if slug in measured:
                return measured[slug]
            if slug in begun:
                raise RuntimeError(f"the interview of {slug} broke earlier in this run")
            if key_failed:
                raise _KeyFailed(f"{slug} is not interviewed: the key failed earlier in this run")
            begun.add(slug)
            interviewed = await made.interview(people[slug], interviewer, choose)
            case = marked(people[slug], interviewed)
            cases.append(case)
            failed = failed or interviewed.failed
            if interviewed.key_failure is not None:
                key_failed = True
                log.error(
                    "the key itself failed (%s), so nobody else is interviewed",
                    interviewed.key_failure,
                )
            profile = interviewed.profile.model_dump(mode="json")
            measured[slug] = Measured(case, {"profile": profile})
            return measured[slug]

        if client is None:
            for slug in people:
                try:
                    await measure(slug)
                except _KeyFailed:
                    break
                except Exception as error:  # LangSmith's own runner goes on to the next too
                    log.error("the interview of %s failed: %s", slug, _kind(error))
        else:
            await run_experiment(
                client,
                DATA_SET,
                measure,
                prefix="interviewer",
                metadata={"interviewer_model": MEASURED.model, "chooser_model": MEASURED.model},
            )
    return failed


def _tell(cases: Sequence[Case], refusals: Sequence[str]) -> list[str]:
    """Prints the marks there are and logs what is missing; gives the people with no marks."""
    marked_people = {case.name for case in cases}
    unmarked = [person.slug for person in PEOPLE if person.slug not in marked_people]
    if cases:
        print(run_line(MEASURED.model, EFFORT, INSTRUCTIONS, date.today()))
        print(report(cases, unmarked))
    if refusals:
        log.error("LangSmith refused part of the run: %s", ", ".join(sorted(set(refusals))))
    if unmarked:
        log.error("no marks for %s", ", ".join(unmarked))
    return unmarked


def _run(
    settings: EvaluationSettings,
    opening: _Opening,
    client: Client | None,
    refusals: list[str],
) -> int:
    cases: list[Case] = []
    failed = False
    # Databases are made and dropped from the server's own. Where DATABASE_URL names
    # that one too, it is connected to, but none of its tables is read.
    server = make_url(settings.database_url.get_secret_value()).set(database="postgres")
    with run_database(server, DATABASE_PREFIX) as database_url:
        _make_tables(database_url)
        try:
            if client is not None:
                rows = [as_row(person) for person in PEOPLE]
                update_data_set(client, DATA_SET, DATA_SET_DESCRIPTION, rows)
            failed = asyncio.run(_interview_everyone(database_url, opening, client, cases))
        except LangSmithError as error:
            refusals.append(_kind(error))
        finally:  # what was paid for is printed, whatever ended the run
            unmarked = _tell(cases, refusals)
    return EXIT_STOPPED if failed or refusals or unmarked else EXIT_FINISHED


def _measure_ratings(arguments: argparse.Namespace, model_factory: ModelFactory | None) -> int:
    try:
        plan = planned(arguments)
    except CannotStart as refusal:
        for reason in refusal.reasons:
            log.error("refusing to start: %s", reason)
        return EXIT_REFUSED
    settings = _settings(AnthropicSettings)
    if settings is None:
        return EXIT_REFUSED
    opening = (model_factory or partial(rating_model, MEASURED))(
        settings.anthropic_api_key.get_secret_value()
    )
    return EXIT_FINISHED if measure(plan, opening) else EXIT_STOPPED


def main(
    argv: Sequence[str] | None = None,
    *,
    interviewer_factory: InterviewModelFactory | None = None,
    chooser_factory: Callable[[str], AbstractAsyncContextManager[Chooser]] | None = None,
    rating_model_factory: ModelFactory | None = None,
) -> int:
    """Interview everyone once, or measure the ratings, and give the exit code.

    The factories are for the tests; without one the real model is asked.
    """
    arguments = _arguments(argv)
    configure_logging()
    if refused_settings():
        return EXIT_REFUSED
    if arguments.part == "ratings":
        return _measure_ratings(arguments, rating_model_factory)
    settings = _settings(
        EvaluationSettings if arguments.without_langsmith else LangSmithRunSettings
    )
    if settings is None:
        return EXIT_REFUSED
    client = None
    # What LangSmith did not take, by kind. The client sends traces, and marks when
    # it can, from threads of its own, where a failure is never raised: it calls back
    # from that thread instead, once it has given up, and before a flush returns.
    refusals: list[str] = []
    if isinstance(settings, LangSmithRunSettings):
        client = Client(
            api_url=settings.langsmith_endpoint,
            api_key=settings.langsmith_api_key.get_secret_value(),
            tracing_error_callback=lambda error: refusals.append(_kind(error)),
            # Left out, each is read from a LANGSMITH_ variable, which may be set for another
            # project. The client then drops traces or their words before it sends them, with
            # nothing to call back about. The people are invented, so nothing needs hiding.
            tracing_sampling_rate=1.0,
            hide_inputs=False,
            hide_outputs=False,
            hide_metadata=False,
        )
    key = settings.anthropic_api_key.get_secret_value()
    try:
        opening = _Opening(
            (interviewer_factory or partial(interview_model, MEASURED))(key),
            (chooser_factory or partial(model_chooser, MEASURED))(key),
        )
        return _run(settings, opening, client, refusals)
    except NoDatabase as error:
        log.error("refusing to start: %s", error)
        return EXIT_REFUSED
    finally:
        if client is not None:
            client.close()
