"""A database created for one process of a test run, or for less, and dropped after it.

Invariant: processes that run tests at once never share a database. Each creates its
own on the shared server and drops it at the end (see
``job_board.evaluation.run_database``), so a run can have several, and several
checkouts can test against one PostgreSQL.
"""

import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine, make_url, text

from job_board.evaluation.run_database import NoDatabase, run_database
from job_board.settings import sqlalchemy_url

# The tests read DATABASE_URL, else this file's URL; never backend/.env, which
# is the service's own and may point at a database the tests must not touch.
EXAMPLE_FILE = Path(__file__).resolve().parents[1] / ".env.example"
START_COMMAND = "docker compose up -d --wait db"
NAME_PREFIX = "job_board_test_"


def example_database_url() -> str:
    for line in EXAMPLE_FILE.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "DATABASE_URL":
            return value.strip()
    raise RuntimeError(f"{EXAMPLE_FILE.name} has no DATABASE_URL= line")


def server_url() -> URL:
    """The server the tests use, converted the way the service converts its URL."""
    raw = os.environ.get("DATABASE_URL") or example_database_url()
    return make_url(sqlalchemy_url(raw))


@contextmanager
def per_run_database(server: URL) -> Iterator[str]:
    """Create ``job_board_test_<UTC time>_<random hex>``, yield its URL, then drop it.

    A server that cannot be reached fails the run with the command that starts
    the local one, never with the URL; it never skips, since a skipped database
    test is a silent gap.
    """
    with ExitStack() as stack:
        refusal = None
        try:
            url = stack.enter_context(run_database(server, NAME_PREFIX))
        except NoDatabase as error:
            refusal = str(error)
        if refusal is not None:
            pytest.fail(
                f"{refusal} for the tests. If it is the local "
                f"database, start it from the repository root with: {START_COMMAND}",
                pytrace=False,
            )
        yield url


def existing(server: URL, names: list[str]) -> set[str]:
    """Which of the databases with these names the server has."""
    admin = create_engine(server)
    with admin.connect() as connection:
        found = connection.execute(
            text("SELECT datname FROM pg_database WHERE datname = ANY(:names)"), {"names": names}
        ).scalars()
        result = set(found)
    admin.dispose()
    return result
