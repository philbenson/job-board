import os
import secrets
import socket
from collections.abc import Iterator
from pathlib import Path

import boto3
import botocore.config
import botocore.session
import pytest
from alembic import command
from alembic.config import Config
from encrypted_database import encrypted_database
from lambda_surroundings import Surroundings, lambda_surroundings
from local_s3 import LocalBucket, local_s3_server
from only_this_computer import reached_for, refuse_every_other_computer
from per_run_database import per_run_database, server_url

from job_board.environment_refusal import GATEWAY_VARIABLE, TRACING_VARIABLES
from job_board.providers.named import PROVIDERS
from job_board.resumes.store import SETTINGS_FROM_NOWHERE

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


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """The URL of a database that exists for this test run only."""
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
    """A second database for this run, at the migrations' head.

    Its own, so the migration tests can take theirs down to nothing and back
    without touching rows another test is reading.
    """
    yield from _migrated_database()


@pytest.fixture(scope="module")
def module_database_url() -> Iterator[str]:
    """A database at the migrations' head for one test module alone.

    For tests that read every row of a table, such as all open postings, and
    so may empty the tables between tests without touching another module's.
    """
    yield from _migrated_database()


@pytest.fixture
def closed_port() -> int:
    """A loopback port with nothing listening on it."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


@pytest.fixture
def silent_port() -> Iterator[int]:
    """A loopback port that accepts connections and never answers."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port: int = server.getsockname()[1]
        yield port


@pytest.fixture(scope="session")
def local_s3() -> Iterator[str]:
    """The address of an S3 server on this machine, running for this test run only."""
    with local_s3_server() as address:
        yield address


@pytest.fixture
def s3_bucket(local_s3: str) -> Iterator[LocalBucket]:
    """A bucket of one test's own on the local S3 server, emptied and removed after."""
    # Built as the service builds its own, reading nothing from the shell's
    # AWS_ variables, ~/.aws or proxy variables, which a test may also set.
    session = botocore.session.Session(session_vars=SETTINGS_FROM_NOWHERE)
    client = boto3.session.Session(botocore_session=session).client(
        "s3",
        endpoint_url=local_s3,
        region_name="us-east-1",
        aws_access_key_id="local-s3-owner",
        aws_secret_access_key="local-s3-owner-secret",
        config=botocore.config.Config(proxies={}),
    )
    bucket = LocalBucket(f"resumes-{secrets.token_hex(6)}", client)
    client.create_bucket(Bucket=bucket.name)
    try:
        yield bucket
    finally:
        for key in bucket.stored_keys():
            client.delete_object(Bucket=bucket.name, Key=key)
        client.delete_bucket(Bucket=bucket.name)
        client.close()


@pytest.fixture
def surroundings(local_s3: str, tmp_path: Path) -> Iterator[Surroundings]:
    """A new Lambda environment; moto's one server answers for every AWS service."""
    with lambda_surroundings(local_s3, tmp_path) as made:
        yield made


@pytest.fixture(scope="module")
def encrypted_database_url(
    module_database_url: str, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[str]:
    """The module's database, at an address that demands encryption."""
    with encrypted_database(module_database_url, tmp_path_factory.mktemp("certificate")) as url:
        yield url
