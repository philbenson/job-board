"""What both functions refuse before any work, and what their errors never say."""

import logging
import os
import traceback
from collections.abc import Callable
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from lambda_surroundings import Surroundings
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY
from sqlalchemy import text

from job_board.environment_refusal import RefusedEnvironment
from job_board.functions import dispatch, scoring
from job_board.functions.database import encrypted, one_runs_engine
from job_board.functions.parameters import secret
from job_board.functions.start import RunFailed, failing_by_kind, start
from job_board.logging_setup import LOGGER_NAME
from job_board.scoring.model import RatingModel
from job_board.settings import sqlalchemy_url

SERVER = "postgresql://scorer:s3cret@db.example.com:5432/jobs"
PRIVATE = ("s3cret", "db.example.com", "scorer")
MESSAGE = {"Records": [{"body": '{"person_id": 1}'}]}


def never_built(key: str) -> nullcontext[RatingModel]:
    raise AssertionError("no model should be built")


def run_dispatch() -> None:
    dispatch.handler({}, None)


def run_scoring() -> None:
    context = SimpleNamespace(get_remaining_time_in_millis=lambda: 900_000)
    scoring.handler(MESSAGE, context, model_factory=never_built)


each_function = pytest.mark.parametrize("run", [run_dispatch, run_scoring])


@each_function
@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("LANGSMITH_TRACING", "true"),
        ("ANTHROPIC_CUSTOM_HEADERS", "X-Api-Key: someone-else"),
        ("ANTHROPIC_LOG", "debug"),
    ],
)
def test_refuses_a_leaking_environment_before_reading_any_setting(
    surroundings: Surroundings, run: Callable[[], None], variable: str, value: str
) -> None:
    # No other setting is there, so any read before the refusal would be the error instead.
    surroundings.environment.setenv(variable, value)
    with pytest.raises(RefusedEnvironment, match=variable) as refusal:
        run()
    assert "someone-else" not in str(refusal.value)


@each_function
def test_refuses_an_address_that_does_not_demand_encryption(
    surroundings: Surroundings, run: Callable[[], None]
) -> None:
    surroundings.environment.setenv("SCORING_QUEUE_URL", surroundings.queue_url)
    surroundings.keep("MODEL_KEY_ENCRYPTION_KEY_PARAMETER", MODEL_KEY_ENCRYPTION_KEY)
    name = surroundings.keep("DATABASE_URL_PARAMETER", SERVER)
    with pytest.raises(RunFailed, match=f"{name} must demand encryption") as refusal:
        run()
    assert not any(private in str(refusal.value) for private in PRIVATE)


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?sslmode=",
        "?sslmode=disable",
        "?sslmode=allow",
        "?sslmode=prefer",
        "?sslmode=Require",
        "?SSLMODE=require",
        "?sslrootcert=system",
        "?sslmode=require&sslmode=disable",
        "?sslmode=disable&sslmode=require",
    ],
)
def test_takes_no_mode_that_may_send_plain_text(query: str) -> None:
    with pytest.raises(RunFailed, match="/example/name"):
        encrypted(sqlalchemy_url(SERVER + query), "/example/name")


@pytest.mark.parametrize("mode", ["require", "verify-ca", "verify-full"])
def test_takes_each_mode_that_demands_encryption_and_keeps_the_addresss_own_options(
    mode: str,
) -> None:
    address = f"{SERVER}?sslmode={mode}&options=-c%20statement_timeout%3D5000"
    url = encrypted(sqlalchemy_url(address), "/example/name")
    options = url.query["options"]
    assert isinstance(options, str)
    assert options.startswith("-c statement_timeout=5000 -c tcp_keepalives_idle=")
    assert (url.password, url.host, url.query["sslmode"]) == ("s3cret", "db.example.com", mode)


async def test_the_server_drops_a_session_whose_client_has_gone_within_a_minute(
    encrypted_database_url: str,
) -> None:
    url = encrypted(sqlalchemy_url(encrypted_database_url), "/example/name")
    async with one_runs_engine(url) as engine, engine.connect() as connection:
        idle, interval, count = [
            int(await connection.scalar(text(f"SELECT current_setting('tcp_keepalives_{part}')")))
            for part in ("idle", "interval", "count")
        ]
        silent = await connection.scalar(text("SHOW idle_session_timeout"))
        silent_inside = await connection.scalar(text("SHOW idle_in_transaction_session_timeout"))
    # Zero would be the server's default, normally two hours before the first question.
    assert idle and interval and count
    assert idle + interval * count <= 60
    # For a proxy that answers the questions for a client that has gone.
    assert (silent, silent_inside) == ("15min", "1min")


@pytest.mark.parametrize(
    ("run", "said"),
    [
        (run_dispatch, "unexpected: OperationalError"),
        (run_scoring, "person 1: unexpected: OperationalError"),
    ],
)
def test_an_unreachable_database_is_named_by_kind_alone(
    surroundings: Surroundings,
    caplog: pytest.LogCaptureFixture,
    closed_port: int,
    run: Callable[[], None],
    said: str,
) -> None:
    surroundings.environment.setenv("SCORING_QUEUE_URL", surroundings.queue_url)
    surroundings.keep("MODEL_KEY_ENCRYPTION_KEY_PARAMETER", MODEL_KEY_ENCRYPTION_KEY)
    surroundings.keep(
        "DATABASE_URL_PARAMETER",
        f"postgresql://scorer:s3cret@127.0.0.1:{closed_port}/jobs?sslmode=require",
    )
    with pytest.raises(RunFailed) as failure:
        run()
    assert str(failure.value) == said
    # What Lambda logs of it, where the driver's own text names the server and the user.
    logged = "".join(traceback.format_exception(failure.value)) + caplog.text
    assert str(closed_port) not in logged and "scorer" not in logged


def test_names_every_refused_parameter_and_no_value(surroundings: Surroundings) -> None:
    database = surroundings.keep("DATABASE_URL_PARAMETER", "mysql://scorer:s3cret@db.example.com/x")
    key = surroundings.keep("MODEL_KEY_ENCRYPTION_KEY_PARAMETER", "s3cret-but-too-short")
    with pytest.raises(RunFailed) as refusal:
        run_scoring()
    assert database in str(refusal.value) and key in str(refusal.value)
    assert not any(private in str(refusal.value) for private in PRIVATE)


def test_remembers_a_parameter_once_read_and_never_a_refusal(
    surroundings: Surroundings,
) -> None:
    name = surroundings.keep("DATABASE_URL_PARAMETER", "the value")
    answering = os.environ["AWS_ENDPOINT_URL"]
    surroundings.environment.setenv("AWS_ENDPOINT_URL", "http://127.0.0.1:1")
    with pytest.raises(RunFailed, match=f"{name}: EndpointConnectionError"):
        secret(name)
    surroundings.environment.setenv("AWS_ENDPOINT_URL", answering)
    assert secret(name) == "the value"
    surroundings.environment.setenv("AWS_ENDPOINT_URL", "http://127.0.0.1:1")
    assert secret(name) == "the value"


def test_a_missing_parameter_is_named_with_the_stores_code(surroundings: Surroundings) -> None:
    with pytest.raises(RunFailed, match="/example/missing: ParameterNotFound"):
        secret("/example/missing")


def test_starting_keeps_libraries_debug_lines_out_of_the_log(surroundings: Surroundings) -> None:
    # The AWS library's own debug lines hold whole answers, the decrypted address included.
    logging.getLogger().setLevel(logging.DEBUG)
    start()
    assert not logging.getLogger("botocore.parsers").isEnabledFor(logging.INFO)
    assert logging.getLogger(f"{LOGGER_NAME}.scoring.batch").isEnabledFor(logging.INFO)


def test_an_unforeseen_error_keeps_its_place_and_loses_its_text() -> None:
    def broken() -> None:
        raise ValueError("postgresql://scorer:s3cret@db.example.com")

    with pytest.raises(RunFailed) as failure, failing_by_kind():
        broken()
    assert str(failure.value) == "unexpected: ValueError"
    assert "broken" in [entry.name for entry in failure.traceback]
