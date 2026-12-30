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
from sqlalchemy import Connection, create_engine

from job_board.environment_refusal import GATEWAY_VARIABLE, TRACING_VARIABLES
from job_board.providers.named import PROVIDERS

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
EACH_PROGRAM = Path(__file__).resolve().parent / "each_program"

# As this file is read, so before any test's module is.
refuse_every_other_computer(but=server_url().host)
os.environ["PYTHONPATH"] = os.pathsep.join(
    filter(None, (str(EACH_PROGRAM), os.environ.get("PYTHONPATH")))
)


@pytest.fixture(autouse=True)
def stays_on_this_computer() -> Iterator[None]:
    """A test that reached for another computer fails, even where it expected a refusal.

    The list is not emptied before the test: what is in it then came late from
    the test before, and is better told of beside the wrong name than lost.
    """
    yield
    refused = reached_for()
    assert not refused, f"a test may reach this computer alone, not {', '.join(refused)}"


@pytest.fixture(autouse=True)
def no_tracing_custom_headers_or_library_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test runs with LangSmith's settings and those refused of each provider unset.

    So none can send a trace, none sends a header the environment added, and
    none is refused for a client's own logging.
    """
    of_providers = [setting.name for one in PROVIDERS.values() for setting in one.refused_settings]
    for name in (*TRACING_VARIABLES, GATEWAY_VARIABLE, *of_providers):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def database_url() -> Iterator[str]:
    """The URL of an empty database that exists for one test only.

    So a test that takes the migrations up and down finds no table and no row that
    another left, whatever order they run in.
    """
    with per_run_database(server_url()) as url:
        yield url


def _migrated_database() -> Iterator[str]:
    with per_run_database(server_url()) as url:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_URL", url)  # the migrations read it, as the service does
            command.upgrade(Config(ALEMBIC_INI), "head")
        yield url


@pytest.fixture(scope="session")
def migrated_database_url() -> Iterator[str]:
    """A database for this process, at the migrations' head, that its tests share."""
    yield from _migrated_database()


@pytest.fixture(scope="module")
def module_database_url() -> Iterator[str]:
    """A database at the migrations' head for one test module alone.

    For tests that read every row of a table, such as all open postings, and
    so may empty the tables between tests without touching another module's.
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

    It is one end of an open connection. A port that is only bound is given to nobody
    either, but macOS leaves whoever connects to it waiting, where a closed port refuses.
    """
    with (
        socket.create_server(("127.0.0.1", 0)) as server,
        socket.create_connection(server.getsockname()) as held,
    ):
        port: int = held.getsockname()[1]
        yield port


@pytest.fixture
def silent_port() -> Iterator[int]:
    """A loopback port that accepts connections and never answers."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port: int = server.getsockname()[1]
        yield port


@pytest.fixture(scope="session")
def local_aws() -> Iterator[str]:
    """The address of a stand-in for AWS on this machine, running for this test run only."""
    with aws_stand_in() as address:
        yield address


@pytest.fixture
def surroundings(local_aws: str, tmp_path: Path) -> Iterator[Surroundings]:
    """A new Lambda environment, whose AWS services are the stand-in's."""
    with lambda_surroundings(local_aws, tmp_path) as made:
        yield made


@pytest.fixture(scope="module")
def encrypted_database_url(
    module_database_url: str, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[str]:
    """The module's database, at an address that demands encryption."""
    with encrypted_database(module_database_url, tmp_path_factory.mktemp("certificate")) as url:
        yield url
