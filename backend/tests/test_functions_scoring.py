"""The scoring function: one message, one person's batch, and which outcomes fail the run."""

import asyncio
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import timedelta

import anthropic
import pytest
from canned_anthropic import (
    EMPTY_BALANCE,
    OWN_LIMIT,
    TIER_CAP,
    TIER_CAP_CODE,
    Reply,
    canned_anthropic,
    error,
    rating,
)
from lambda_surroundings import Surroundings, off_the_loop
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models import LanguageModelInput
from langchain_core.runnables import RunnableLambda
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from test_scoring_batch import (
    GOOD,
    SERVICE_KEY,
    UNREADABLE,
    Fake,
    a_day_later,
    add_answered,
    add_person,
    add_posting,
    add_postings,
    connection_error,
    deletes,
    failure_of,
    scores_of,
    status_error,
)
from with_anthropic import anthropic_model

from job_board.functions import scoring
from job_board.functions.start import RunFailed
from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.sealing import seal
from job_board.providers import anthropic_chat
from job_board.providers.anthropic import ANTHROPIC
from job_board.providers.failed_requests import UnreadableReply
from job_board.scoring import batch, graph
from job_board.scoring.batch import BATCH_SIZE, LOCK_CLASS, time_for_one_rating
from job_board.scoring.daily_limit import DAILY_LIMIT
from job_board.scoring.model import ModelFactory, Rating

FIFTEEN_MINUTES = 900.0


@dataclass
class LimitedTime:
    """Lambda's context, with this many seconds left each time it is asked, the last one again."""

    seconds: list[float]

    def get_remaining_time_in_millis(self) -> int:
        return int(1000 * (self.seconds.pop(0) if len(self.seconds) > 1 else self.seconds[0]))


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture(autouse=True)
def scoring_settings(surroundings: Surroundings, encrypted_database_url: str) -> None:
    surroundings.keep("DATABASE_URL_PARAMETER", encrypted_database_url)
    surroundings.keep("MODEL_KEY_ENCRYPTION_KEY_PARAMETER", MODEL_KEY_ENCRYPTION_KEY)


def event(*bodies: str) -> dict[str, object]:
    """The queue's event, with the fields around a message that Lambda adds."""
    return {
        "Records": [
            {"messageId": "1", "body": body, "attributes": {}, "eventSource": "aws:sqs"}
            for body in bodies
        ]
    }


async def run(person: int, fake: ModelFactory, *seconds: float) -> None:
    context = LimitedTime(list(seconds) or [FIFTEEN_MINUTES])
    message = event(json.dumps({"person_id": person}))
    await off_the_loop(lambda: scoring.handler(message, context, model_factory=fake))


def sealed_elsewhere(plain: str, person: int) -> bytes:
    return seal(plain, person, "anthropic", service_key=secrets.token_bytes(32))


def broken(plain: str, person: int) -> bytes:
    """Sealed under this service key, for someone else, so it names the key and does not open."""
    return seal(plain, person + 1, "anthropic", service_key=SERVICE_KEY)


async def test_rates_the_persons_postings_and_nobody_elses_in_one_run_after_another(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person, other = await add_person(engine), await add_person(engine)
    first = await add_posting(engine)
    fake = Fake(GOOD)
    await run(person, fake)
    assert await scores_of(engine, person) == [(first, "scored", 4)]
    assert f"person {person}: 1 rated, 0 unreadable, finished" in caplog.messages

    second = await add_posting(engine)
    await run(person, fake)  # the same process, a new event loop
    assert await scores_of(engine, person) == [(first, "scored", 4), (second, "scored", 4)]
    assert await scores_of(engine, other) == []


async def test_one_message_after_another_in_one_process_reaches_anthropic(
    engine: AsyncEngine,
) -> None:
    # LangChain keeps its connections for the whole process, and each message's run
    # has an event loop of its own: a connection left open would fail the next run.
    person = await add_person(engine)
    with canned_anthropic(rating(4, "Fits."), keeps_open=True) as server:
        for done in (1, 2, 3):
            await add_posting(engine)
            await run(
                person, lambda key: anthropic_model(key, base_url=server.url, timeout_seconds=5.0)
            )
            assert len(await scores_of(engine, person)) == len(server.received) == done


async def test_a_connection_that_never_completes_fails_the_run_and_a_slow_reply_does_not(
    engine: AsyncEngine, silent_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic_chat, "CONNECT_SECONDS", 0.5)
    # As in the service, the whole request may take no longer than the reply may: were
    # connecting given that long too, this would run out first, as if Anthropic were slow.
    monkeypatch.setattr(graph, "reply_seconds", lambda provider: 1.0)
    person = await add_person(engine)
    await add_posting(engine)

    def reaching(scheme: str) -> ModelFactory:
        url = f"{scheme}://127.0.0.1:{silent_port}"
        return lambda key: anthropic_model(key, base_url=url, timeout_seconds=1.0)

    with pytest.raises(RunFailed, match=f"^person {person}: connection-error$"):
        await run(person, reaching("https"))  # accepted, its encryption never agreed
    await run(person, reaching("http"))  # connected, the request sent, no reply


async def test_a_rating_longer_than_the_time_kept_for_one_is_given_up_and_ends_the_run_well(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(graph, "reply_seconds", lambda provider: 0.2)
    person = await add_person(engine)
    await add_posting(engine)

    async def slowly(messages: LanguageModelInput) -> Rating:
        await asyncio.sleep(1)
        return GOOD

    await run(person, lambda key: nullcontext(RunnableLambda(slowly)))
    assert await scores_of(engine, person) == []
    assert caplog.messages[-1] == f"person {person}: 0 rated, 0 unreadable, stopped: timed-out"


async def test_stops_between_ratings_on_lambdas_own_clock_and_the_next_message_goes_on(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    fake = Fake(GOOD)
    enough = time_for_one_rating(ANTHROPIC)
    await run(person, fake, enough + 1, enough - 1)
    assert (fake.calls, len(await scores_of(engine, person))) == (1, 1)
    assert f"person {person}: 1 rated, 0 unreadable, out of time" in caplog.messages
    await run(person, fake)
    assert (fake.calls, len(await scores_of(engine, person))) == (2, 2)


@pytest.mark.parametrize(
    "refusal",
    [
        status_error(401),
        status_error(402),
        status_error(403),
        status_error(408),
        status_error(429),
        status_error(500),
        status_error(529),
        connection_error(anthropic.APITimeoutError),
    ],
    ids=lambda error: f"{type(error).__name__}-{getattr(error, 'status_code', 'none')}",
)
async def test_what_the_next_dispatch_will_try_again_ends_the_run_well(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, refusal: anthropic.APIError
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    await run(person, Fake(refusal))
    [line] = [r for r in caplog.records if r.getMessage().startswith(f"person {person}:")]
    assert "stopped: " in line.getMessage() and line.levelno == logging.WARNING


async def test_a_second_reply_that_cannot_be_read_fails_the_run_and_one_does_not(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    for _ in range(3):
        await add_posting(engine)
    unknown = Reply(200, {"answer": "of an unknown shape"})

    async def asked(*replies: Reply) -> int:
        with canned_anthropic(*replies) as server:
            await run(
                person, lambda key: anthropic_model(key, base_url=server.url, timeout_seconds=5.0)
            )
            return len(server.received)

    with pytest.raises(RunFailed, match=f"^person {person}: unreadable-reply$"):
        await asked(unknown)
    assert await scores_of(engine, person) == []  # so each is asked about again, in a day
    assert "a reply that came could not be read: TypeError" in caplog.messages
    await a_day_later(engine)
    assert await asked(unknown, rating(4, "Fits.")) == 3
    assert caplog.messages[-1] == f"person {person}: 2 rated, 0 unreadable, finished"


async def test_one_unreadable_reply_with_nothing_else_to_ask_about_fails_one_run_alone(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    # That run did nothing useful. The queue then gives its message out again.
    person = await add_person(engine)
    await add_posting(engine)
    fake = Fake(UnreadableReply("TypeError"))
    with pytest.raises(RunFailed, match=f"^person {person}: unreadable-reply$"):
        await run(person, fake)
    await run(person, fake)
    assert fake.calls == 1
    assert caplog.messages[-1] == f"person {person}: 0 rated, 0 unreadable, finished"


async def test_five_first_replies_with_no_rating_in_them_fail_the_run(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_postings(engine, BATCH_SIZE)
    with pytest.raises(RunFailed, match=f"^person {person}: unusable-replies$"):
        await run(person, Fake(UNREADABLE))


async def test_a_refusal_that_is_not_anthropics_own_fails_the_run_and_leaves_the_key(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    with canned_anthropic(Reply(403, {"message": "Forbidden"})) as server:
        with pytest.raises(RunFailed, match=f"^person {person}: blocked-403$"):
            await run(
                person, lambda key: anthropic_model(key, base_url=server.url, timeout_seconds=5.0)
            )
        assert len(server.received) == 1  # it would meet every request, so no second is sent
    assert await failure_of(engine, person) == (None, False)


async def test_one_posting_passed_over_ends_the_run_well(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    await run(person, Fake(status_error(400)))
    assert caplog.messages[-1] == f"person {person}: 0 rated, 0 unreadable, 1 refused, finished"


async def test_a_connection_lost_after_a_refusal_ends_the_run_well(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    # A refusal is an answer: Anthropic could be reached.
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    await run(person, Fake(status_error(400), connection_error(anthropic.APIConnectionError)))
    assert caplog.messages[-1].endswith("stopped: connection-error")


async def test_a_connection_lost_after_a_request_with_no_answer_fails_the_run(
    engine: AsyncEngine,
) -> None:
    # Passing one posting over must not read as having reached Anthropic.
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    late, lost = anthropic.APITimeoutError, anthropic.APIConnectionError
    with pytest.raises(RunFailed, match=f"^person {person}: connection-error$"):
        await run(person, Fake(connection_error(late), connection_error(lost)))


async def test_a_person_at_their_daily_limit_ends_the_run_well_and_asks_nothing(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    await add_answered(engine, person, DAILY_LIMIT)
    await add_posting(engine)
    fake = Fake(GOOD)
    await run(person, fake)
    assert fake.calls == 0
    assert f"person {person}: 0 rated, 0 unreadable, daily limit reached" in caplog.messages


@pytest.mark.parametrize("first", [GOOD, UNREADABLE], ids=["rated", "unreadable"])
async def test_a_connection_lost_midway_ends_the_run_well(
    engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
    first: Rating | OutputParserException,
) -> None:
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    await run(person, Fake(first, connection_error(anthropic.APIConnectionError)))
    assert len(await scores_of(engine, person)) == 1
    assert caplog.messages[-1].endswith("stopped: connection-error")


@pytest.mark.parametrize(
    ("refusal", "reason"),
    [
        (error(400, "invalid_request_error", EMPTY_BALANCE), "no-credit"),
        (error(400, "invalid_request_error", OWN_LIMIT), "spend-limit"),
        (error(429, "rate_limit_error", TIER_CAP, TIER_CAP_CODE), "spend-limit"),
    ],
    ids=["empty balance", "own limit", "tier's cap"],
)
async def test_an_empty_balance_and_a_spending_limit_end_the_run_well(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, refusal: Reply, reason: str
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    with canned_anthropic(refusal) as server:
        await run(
            person, lambda key: anthropic_model(key, base_url=server.url, timeout_seconds=5.0)
        )
    assert f"person {person}: 0 rated, 0 unreadable, stopped: {reason}" in caplog.messages


@pytest.mark.parametrize(
    ("refusal", "reason"),
    [
        (status_error(404), "model-not-found"),
        # Before anything was rated, so most likely nobody's run can reach Anthropic.
        (connection_error(anthropic.APIConnectionError), "connection-error"),
        (status_error(400), "refused-400"),
        (RuntimeError("sk-ant-api03-quoted"), "unexpected: RuntimeError"),
    ],
)
async def test_what_the_operator_must_see_fails_the_run(
    engine: AsyncEngine, refusal: Exception, reason: str
) -> None:
    person = await add_person(engine)
    for _ in range(2):  # one refusal alone is passed over
        await add_posting(engine)
    with pytest.raises(RunFailed) as failure:
        await run(person, Fake(refusal))
    assert str(failure.value) == f"person {person}: {reason}"


async def test_a_sealed_key_that_is_broken_fails_the_run(engine: AsyncEngine) -> None:
    person = await add_person(engine, sealed=broken)
    await add_posting(engine)
    with pytest.raises(RunFailed, match=f"person {person}: unopenable"):
        await run(person, Fake(GOOD))


async def test_a_person_already_being_scored_is_left_to_that_run(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    fake = Fake(GOOD)
    async with engine.connect() as holder:
        await holder.execute(
            text("SELECT pg_advisory_lock(:lock, :person)"), {"lock": LOCK_CLASS, "person": person}
        )
        await run(person, fake)
        await holder.execute(text("SELECT pg_advisory_unlock_all()"))
    assert fake.calls == 0
    assert f"person {person}: 0 rated, 0 unreadable, locked" in caplog.messages


async def test_the_locks_own_session_ends_by_itself_once_a_killed_run_leaves_it_silent(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    timeouts: list[object] = []

    async def asked(lock: AsyncConnection, person_id: int) -> bool:
        held = text(
            "SELECT count(*) FROM pg_locks WHERE pid = pg_backend_pid() AND objid = :person"
        )
        assert await lock.scalar(held, {"person": person}) == 1
        for limit in ("idle_session_timeout", "idle_in_transaction_session_timeout"):
            timeouts.append(await lock.scalar(text(f"SHOW {limit}")))
        return True

    # A private name, since nothing else hands a test the lock's own session.
    monkeypatch.setattr(batch, "_still_locked", asked)
    await run(person, Fake(GOOD))
    assert timeouts == ["15min", "1min"]


async def test_a_person_gone_since_the_dispatch_ends_the_run_well(engine: AsyncEngine) -> None:
    await run(1, Fake(GOOD))


@pytest.mark.parametrize(
    "reply",
    [GOOD, connection_error(anthropic.APIConnectionError)],
    ids=["rated", "connection-lost"],
)
async def test_a_person_deleted_while_the_model_answers_ends_the_run_well(
    engine: AsyncEngine, module_database_url: str, reply: object
) -> None:
    # A run that failed would be tried again, and its message set aside for an operator.
    person = await add_person(engine)
    await add_posting(engine)
    fake = Fake(reply, meanwhile=deletes(module_database_url, person))
    await run(person, fake)
    assert fake.calls == 1


async def test_one_key_sealed_under_another_service_key_is_a_warning(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine, sealed=sealed_elsewhere)
    # Dispatch holds the other back, and their key still shows that the service key is right.
    await add_person(engine, profile_age=timedelta(0))
    await add_posting(engine)
    await run(person, Fake(GOOD))
    [line] = [r for r in caplog.records if r.getMessage().startswith(f"person {person}:")]
    assert line.levelno == logging.WARNING and "not-sealed" in line.getMessage()


async def test_a_service_key_nobodys_key_is_sealed_under_fails_the_run(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine, sealed=sealed_elsewhere)
    await add_person(engine, sealed=sealed_elsewhere)
    await add_person(engine, {})  # sealed under this one, but not among those to be scored
    await add_posting(engine)
    with pytest.raises(RunFailed, match="MODEL_KEY_ENCRYPTION_KEY_PARAMETER"):
        await run(person, Fake(GOOD))


PERSONAL = "ada@example.com"


@pytest.mark.parametrize(
    "malformed",
    [
        {},
        [],
        event(),
        event('{"person_id": 1}', '{"person_id": 2}'),
        {"Records": [{"body": {"person_id": 1}}]},
        event(PERSONAL),
        event(f'"{PERSONAL}"'),
        event("{}"),
        event('{"person_id": "1"}'),
        event('{"person_id": 1.0}'),
        event('{"person_id": true}'),
        event('{"person_id": 0}'),
        event('{"person_id": -1}'),
        event(f'{{"person_id": 1, "email": "{PERSONAL}"}}'),
    ],
    ids=json.dumps,
)
def test_a_malformed_message_is_refused_by_its_shape_and_never_quoted(
    caplog: pytest.LogCaptureFixture, malformed: object
) -> None:
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    with pytest.raises(RunFailed, match="malformed message: expected one record") as refusal:
        scoring.handler(malformed, LimitedTime([FIFTEEN_MINUTES]), model_factory=Fake(GOOD))
    assert PERSONAL not in str(refusal.value) + caplog.text
    assert refusal.value.__suppress_context__
