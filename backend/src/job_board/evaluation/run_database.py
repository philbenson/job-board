"""A database made for one run, and dropped after it.

Invariant: runs never share a database, and a run reads no row it did not
write. Each makes its own, uniquely named, on a shared server, and drops it at
the end. A run killed before its end leaves its database behind, so each run
first drops those of its own kind older than ``STALE_AFTER``. The tests make
theirs here too, under another prefix.
"""

import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import URL, Connection, create_engine, text
from sqlalchemy.exc import OperationalError, ProgrammingError

CONNECT_TIMEOUT_SECONDS = 5  # a server that is down should fail the run promptly, not hang it
TIMESTAMP_FORMAT = "%Y%m%d%H%M%S"  # UTC
# Far longer than any run, so a live parallel run's database is never dropped.
STALE_AFTER = timedelta(hours=24)


class NoDatabase(Exception):
    """No database could be made for the run. Its text never holds the server's URL."""


def created_at(name: str, prefix: str) -> datetime | None:
    """When a run's database was made, from its name; None for any other name."""
    match = re.fullmatch(rf"{re.escape(prefix)}(\d{{14}})_[0-9a-f]+", name)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), TIMESTAMP_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


def _drop_stale_databases(connection: Connection, prefix: str, now: datetime) -> None:
    """Drop the databases left by runs that never finished."""
    names = connection.execute(
        text("SELECT datname FROM pg_database WHERE starts_with(datname, :prefix)"),
        {"prefix": prefix},
    ).scalars()
    stale = [
        name
        for name in names
        if (created := created_at(name, prefix)) is not None and now - created > STALE_AFTER
    ]
    for name in stale:  # each is the prefix, then digits and hex only
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@contextmanager
def run_database(server: URL, prefix: str) -> Iterator[str]:
    """Make ``<prefix><UTC time>_<random hex>``, yield its URL, then drop it.

    ``server`` names the database to connect to while making and dropping it,
    where nothing else is read or written. ``prefix`` is lower-case letters
    and underscores, and names this kind of run alone.
    """
    now = datetime.now(UTC)
    name = f"{prefix}{now:{TIMESTAMP_FORMAT}}_{secrets.token_hex(6)}"
    admin = create_engine(
        server,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )
    refusal = None
    try:
        try:
            with admin.connect() as connection:
                _drop_stale_databases(connection, prefix, now)
                connection.execute(text(f'CREATE DATABASE "{name}"'))
        except OperationalError:
            refusal = "could not connect to PostgreSQL"
        except ProgrammingError:
            refusal = "PostgreSQL would not make a database for this user"
        if refusal is not None:  # raised outside the except block, so no driver message rides along
            raise NoDatabase(refusal)
        try:
            yield server.set(database=name).render_as_string(hide_password=False)
        finally:
            with admin.connect() as connection:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        admin.dispose()
