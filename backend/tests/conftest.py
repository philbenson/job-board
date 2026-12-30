import os
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from aws_stand_in import aws_stand_in
from encrypted_database import encrypted_database
from lambda_surroundings import Surroundings, lambda_surroundings
from only_this_computer import reached_for, refuse_every_other_computer
from per_run_database import per_run_database, server_url
from repository_paths import BACKEND, TESTS
from sqlalchemy import Connection, create_engine

from job_board.environment_refusal import GATEWAY_VARIABLE, TRACING_VARIABLES
from job_board.providers.named import PROVIDERS

ALEMBIC_INI = BACKEND / "alembic.ini"
EACH_PROGRAM = TESTS / "each_program"

# Here, so that it holds before any test's module is read.
refuse_every_other_computer(but=server_url().host)
# A Python program that a test starts is held to the same: it runs ``sitecustomize.py`` there.
os.environ["PYTHONPATH"] = os.pathsep.join(
    filter(None, (str(EACH_PROGRAM), os.environ.get("PYTHONPATH")))
)


@pytest.fixture(autouse=True)
def stays_on_this_computer() -> Iterator[None]:
    """A test that reached for another computer fails, even where it expected a refusal.

    The list is not emptied before the test: what it holds then came late from the test before, and
    is better told of under the wrong name than lost.
    """
    yield
    refused = reached_for()
    assert not refused, f"a test may reach this computer alone, not {', '.join(refused)}"


@pytest.fixture(autouse=True)
def no_tracing_custom_headers_or_library_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unsets LangSmith's settings and those refused of each provider: no test sends a trace or a
    header the environment added, and none is refused for a client's own logging.
    """
    of_providers = [setting.name for one in PROVIDERS.values() for setting in one.refused_settings]
    for name in (*TRACING_VARIABLES, GATEWAY_VARIABLE, *of_providers):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def database_url() -> Iterator[str]:
    """An empty database for one test only, such as one that takes the migrations up and down."""
    with per_run_database(server_url()) as url:
        yield url


def _migrated_database() -> Iterator[str]:
    with per_run_database(server_url()) as url:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_URL", url)  # where the migrations read it
            command.upgrade(Config(ALEMBIC_INI), "head")
        yield url


@pytest.fixture(scope="session")
def migrated_database_url() -> Iterator[str]:
    """A database at the migrations' head, shared by the tests of this process."""
    yield from _migrated_database()


@pytest.fixture(scope="module")
def module_database_url() -> Iterator[str]:
    """A database at the migrations' head for one test module alone.

    For tests that read every row of a table, such as all open postings, and so may empty the tables
    without touching another module's.
    """
    yield from _migrated_database()


@pytest.fixture
def connection(migrated_database_url: str) -> Iterator[Connection]:
    """A connection whose writes are rolled back when the test ends."""
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        yield connection
        connection.rollback()
    engine.dispose()


@pytest.fixture
def closed_port() -> Iterator[int]:
    """A loopback port with nothing listening on it, and given to no other program meanwhile.

    It is one end of an open connection. A port that is only bound is not given away either, but
    macOS leaves whoever connects to it waiting, where a closed port refuses.
    """
    with (
        socket.create_server(("127.0.0.1", 0)) as server,
        socket.create_connection(server.getsockname()) as held,
    ):
        port: int = held.getsockname()[1]
        yield port


@pytest.fixture
def silent_port() -> Iterator[int]:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port: int = server.getsockname()[1]
        yield port


@pytest.fixture(scope="session")
def local_aws() -> Iterator[str]:
    with aws_stand_in() as address:
        yield address


@pytest.fixture
def surroundings(local_aws: str, tmp_path: Path) -> Iterator[Surroundings]:
    with lambda_surroundings(local_aws, tmp_path) as made:
        yield made


@pytest.fixture(scope="module")
def encrypted_database_url(
    module_database_url: str, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[str]:
    with encrypted_database(module_database_url, tmp_path_factory.mktemp("certificate")) as url:
        yield url
