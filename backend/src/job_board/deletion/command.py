"""``python -m job_board.deletion --person <number or sign-in id>``: delete one person's data.

For whoever runs the service, when the person cannot ask for it themselves.
Exits 0 when the person was deleted; 1 when nobody was, since no one here has
that number or id, something of theirs was still being saved, or the database
did not answer; 2 when it refused to start. It needs only DATABASE_URL, read
from the environment or a .env file in the working directory.

It ends with a traceback, and 1, when the connection breaks. If that was as it
committed, the person may be deleted with no line to say so. Running it again
settles it: that nobody has the number or id then means they are.

Invariant: it never repeats what was typed, which may be an email address by
mistake, and it names a person by their number alone.
"""

import argparse
import asyncio
import logging
import re
from collections.abc import Sequence
from typing import NoReturn

from pydantic import ValidationError
from sqlalchemy import select

from job_board.database import make_engine, make_sessionmaker
from job_board.deletion.removal import StillBeingSaved, delete_everything_of
from job_board.logging_setup import configure_logging
from job_board.models import Person
from job_board.settings import EXPECTED_FORM, DatabaseSettings

EXIT_DELETED = 0
EXIT_NOT_DELETED = 1
EXIT_REFUSED = 2

# Eighteen digits always fit the column of a person's number.
NUMBER = re.compile(r"[1-9][0-9]{0,17}")
SIGN_IN_ID = re.compile(r"user_[A-Za-z0-9]+")  # as Clerk makes them
REFUSAL = (
    "nothing was deleted. Say whom with --person and nothing else: by their number here, "
    "or by the id Clerk gives their account, which begins with user_"
)

log = logging.getLogger(__name__)


class _Arguments(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        """Refuses without ``message``, which can quote what was typed."""
        self.exit(EXIT_REFUSED, f"{self.format_usage()}{self.prog}: {REFUSAL}\n")


def _person(typed: str) -> int | str:
    """A person's number, or their sign-in id."""
    if NUMBER.fullmatch(typed):
        return int(typed)
    if SIGN_IN_ID.fullmatch(typed):
        return typed
    raise ValueError


async def _delete(database_url: str, person: int | str) -> int:
    engine = make_engine(database_url)
    try:
        async with make_sessionmaker(engine)() as session:
            number = (
                person
                if isinstance(person, int)
                else await session.scalar(select(Person.id).where(Person.clerk_user_id == person))
            )
            if number is None or not await delete_everything_of(session, number):
                log.error(
                    "nothing was deleted: nobody here has that number or sign-in id. "
                    "Whoever had it may be deleted already"
                )
                return EXIT_NOT_DELETED
    except StillBeingSaved:
        log.error("nothing was deleted: something of theirs was still being saved. Run this again")
        return EXIT_NOT_DELETED
    finally:
        await engine.dispose()
    return EXIT_DELETED


def main(argv: Sequence[str] | None = None) -> int:
    """Delete the person the arguments name and give the exit code."""
    configure_logging()
    parser = _Arguments(
        prog="python -m job_board.deletion",
        description="Deletes everything the service keeps of one person. It asks nothing first, "
        "and it cannot be undone.",
    )
    parser.add_argument(
        "--person",
        required=True,
        type=_person,
        metavar="NUMBER_OR_ID",
        help="their number here, or the id Clerk gives their account, which begins with user_",
    )
    person: int | str = parser.parse_args(argv).person
    try:
        settings = DatabaseSettings()
    except ValidationError:
        log.error(
            "refusing to start: DATABASE_URL is missing or malformed. Its form is %s", EXPECTED_FORM
        )
        return EXIT_REFUSED
    return asyncio.run(_delete(settings.database_url.get_secret_value(), person))
