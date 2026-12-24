"""The ratings part of ``python -m job_board.evaluation``: its arguments and one run.

Nothing is sent until the whole file is checked and the number of calls is
within the limit. The report is printed whatever ends the run, Ctrl-C included.
"""

import argparse
import asyncio
import logging
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from job_board.evaluation.ratings.labeled_set import INVENTED, CannotStart, read_labeled_set
from job_board.evaluation.ratings.report import agreement
from job_board.evaluation.ratings.runs import Outcomes, Plan, rate_labeled
from job_board.scoring.model import RatingModel

__all__ = ["CannotStart", "add_arguments", "measure", "planned"]

DEFAULT_CALLS = 30  # the invented set once, and a little more; a mistyped file costs no more

DESCRIPTION = (
    "Rates a file of postings a person has labeled from 1 to 5, as the service would rate them, "
    "and prints how far the ratings agree with the labels. Nothing is written to a database or "
    "sent to LangSmith."
)
COST = (
    "A run makes one call to the model for each posting, times --times, paid with "
    "ANTHROPIC_API_KEY. The prompt, the checks before it and the posting's text are the "
    "service's own."
)

log = logging.getLogger(__name__)


def _from_one(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError("must be a whole number from 1")
    return number


def add_arguments(parts: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = parts.add_parser(
        "ratings",
        help="measure how far the ratings agree with a person's own labels",
        description=DESCRIPTION,
        epilog=COST,
    )
    parser.add_argument(
        "file",
        nargs="?",
        type=Path,
        default=INVENTED,
        help="the labeled postings, as JSON; a real person's file belongs outside this "
        "repository, which is public, and is refused inside it. Left out, an invented set "
        "that comes with the repository is rated, whose labels measure nobody",
    )
    parser.add_argument(
        "--times",
        type=_from_one,
        default=1,
        metavar="N",
        help="rate each posting N times, and say how much the ratings move between runs",
    )
    parser.add_argument(
        "--calls",
        type=_from_one,
        default=DEFAULT_CALLS,
        metavar="N",
        help="the most calls to the model this run may make (%(default)s unless given)",
    )


def planned(arguments: argparse.Namespace) -> Plan:
    """The run the arguments ask for, or CannotStart."""
    plan = Plan(read_labeled_set(arguments.file), times=arguments.times)
    if plan.calls > arguments.calls:
        raise CannotStart(
            [
                f"this would call the model {plan.calls} times, more than the {arguments.calls}"
                f" allowed: add --calls {plan.calls} to allow it"
            ]
        )
    return plan


def measure(plan: Plan, opening: AbstractAsyncContextManager[RatingModel]) -> bool:
    """Rates and prints; True when every call was made and answered, whatever the agreement."""
    log.info("calling the model %d times", plan.calls)
    outcomes = Outcomes(plan.calls)
    try:
        asyncio.run(rate_labeled(plan, opening, outcomes))
    finally:
        print(agreement(plan, outcomes))
    return outcomes.whole
