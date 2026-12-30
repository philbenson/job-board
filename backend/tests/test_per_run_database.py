import re
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import per_run_database as module
import pytest
from per_run_database import START_COMMAND, existing, per_run_database, server_url
from sqlalchemy import URL, Connection, Engine, create_engine, event, make_url, text

from job_board.evaluation.run_database import STALE_AFTER, run_database

NAME = re.compile(r"job_board_test_\d{14}_[0-9a-f]+")
# A prefix of these tests' own, so that the start of another checkout's run on
# the same server cannot drop what they plant.
SWEPT = "job_board_sweep_test_"


@pytest.fixture
def nobody_else_sweeps() -> Iterator[None]:
    """Waits for the other runs of the tests that plant databases under the one prefix.

    Each would drop what another has planted. The server ends the lock with its
    session, so a run that is killed holds up none.
    """
    admin = create_engine(server_url())
    with admin.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(hashtext(:name))"), {"name": SWEPT})
        yield
    admin.dispose()


@contextmanager
def databases(server: URL, names: list[str]) -> Iterator[None]:
    """Create databases by name for a test, and drop whatever is left of them after."""
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            for name in names:
                connection.execute(text(f'CREATE DATABASE "{name}"'))
        yield
    finally:
        with admin.connect() as connection:
            for name in names:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_creates_a_fresh_database_and_drops_it() -> None:
    server = server_url()
    with per_run_database(server) as url:
        name = make_url(url).database
        assert name is not None
        assert NAME.fullmatch(name)
        assert name != server.database
        engine = create_engine(url)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT current_database()")).scalar_one() == name
        engine.dispose()
    assert existing(server, [name]) == set()


def test_two_runs_at_once_get_different_databases() -> None:
    server = server_url()
    with per_run_database(server) as first, per_run_database(server) as second:
        assert make_url(first).database != make_url(second).database


def made(ago: timedelta, suffix: str) -> str:
    return f"{SWEPT}{datetime.now(UTC) - ago:%Y%m%d%H%M%S}_{suffix}"


@contextmanager
def connected(server: URL, name: str) -> Iterator[Connection]:
    engine = create_engine(server.set(database=name))
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


@pytest.mark.usefixtures("nobody_else_sweeps")
def test_drops_databases_older_than_a_day_that_nothing_is_connected_to() -> None:
    server = server_url()
    old = STALE_AFTER + timedelta(hours=1)
    stale, in_use = made(old, "0123456789ab"), made(old, "0123456789ac")
    recent = made(timedelta(hours=1), "0123456789ab")
    alike = [f"{SWEPT}0123456789ab", f"{stale}_kept"]
    planted = [stale, in_use, recent, *alike]

    with databases(server, planted), connected(server, in_use) as session:
        with run_database(server, SWEPT):
            assert existing(server, planted) == {in_use, recent, *alike}
        assert session.execute(text("SELECT 1")).scalar_one() == 1


@pytest.mark.usefixtures("nobody_else_sweeps")
def test_a_session_that_connects_as_its_old_database_is_dropped_keeps_it() -> None:
    """PostgreSQL then refuses the drop, after waiting some seconds, and the run goes on."""
    server = server_url()
    stale = made(STALE_AFTER + timedelta(hours=1), "0123456789ad")
    sessions = ExitStack()
    late: list[Connection] = []

    def connect_first(_connection: Connection, _cursor: object, statement: str, *_: object) -> None:
        if statement.startswith("DROP DATABASE") and stale in statement and not late:
            late.append(sessions.enter_context(connected(server, stale)))

    with databases(server, [stale]), sessions:
        event.listen(Engine, "before_cursor_execute", connect_first)
        try:
            with run_database(server, SWEPT) as url:
                own = make_url(url).database or ""
                assert existing(server, [stale, own]) == {stale, own}
        finally:
            event.remove(Engine, "before_cursor_execute", connect_first)
        assert [session.execute(text("SELECT 1")).scalar_one() for session in late] == [1]


def test_reads_the_example_file_when_no_url_is_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    example = tmp_path / ".env.example"
    example.write_text(
        "# a comment\nDATABASE_URL=postgres://someone:pw@db.example.com:6543/other\n"
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(module, "EXAMPLE_FILE", example)
    url = server_url()
    assert url.drivername == "postgresql+psycopg"
    assert (url.host, url.port, url.database) == ("db.example.com", 6543, "other")


def test_prefers_the_database_url_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://someone:pw@db.example.com:6543/other")
    url = server_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db.example.com"


def test_an_unreachable_server_fails_the_run_with_the_start_command(closed_port: int) -> None:
    server = make_url(f"postgresql+psycopg://job_board:s3cret@127.0.0.1:{closed_port}/job_board")
    with pytest.raises(pytest.fail.Exception) as raised, per_run_database(server):
        pass
    message = str(raised.value)
    assert "could not connect to PostgreSQL" in message
    assert START_COMMAND in message
    for leak in ("s3cret", str(closed_port), "127.0.0.1"):
        assert leak not in message
