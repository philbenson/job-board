"""The dispatch function: who gets a message, what it holds, and what fails the run."""

import json
import logging
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from lambda_surroundings import Surroundings, off_the_loop
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from statements_sent import pages_read, statements_sent
from test_scoring_batch import TITLES, add_answered, add_person, add_posting

from job_board.functions import dispatch
from job_board.functions.start import RunFailed
from job_board.logging_setup import LOGGER_NAME
from job_board.scoring.daily_limit import DAILY_LIMIT
from job_board.scoring.people import SETTLED_AFTER

NOBODY = 0  # the number of no person


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
def dispatching(surroundings: Surroundings, encrypted_database_url: str) -> Surroundings:
    surroundings.keep("DATABASE_URL_PARAMETER", encrypted_database_url)
    surroundings.environment.setenv("SCORING_QUEUE_URL", surroundings.queue_url)
    return surroundings


async def run() -> None:
    await off_the_loop(lambda: dispatch.handler({"source": "aws.scheduler"}, None))


async def mark_scored(
    engine: AsyncEngine, person: int, posting: int, outcome: str = "scored"
) -> None:
    read = outcome == "scored"
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
                "VALUES (:person, :posting, :outcome, :score, :reason, 'a-model')"
            ),
            {
                "person": person,
                "posting": posting,
                "outcome": outcome,
                "score": 4 if read else None,
                "reason": "A match." if read else None,
            },
        )


async def test_queues_one_message_for_each_person_with_a_posting_to_be_scored(
    engine: AsyncEngine, dispatching: Surroundings, caplog: pytest.LogCaptureFixture
) -> None:
    first_posting, second_posting = await add_posting(engine), await add_posting(engine)
    await add_posting(engine, closed=True)
    nothing_scored = await add_person(engine)
    one_left = await add_person(engine)
    await mark_scored(engine, one_left, first_posting)
    all_scored = await add_person(engine)  # only the closed posting has no score
    await mark_scored(engine, all_scored, first_posting)
    await mark_scored(engine, all_scored, second_posting)
    await add_person(engine, key="")
    await add_person(engine, failure="no-credit")
    await add_person(engine, {})

    await run()
    bodies = dispatching.queued()
    assert sorted(bodies) == [
        f'{{"person_id": {nothing_scored}}}',
        f'{{"person_id": {one_left}}}',
    ]
    assert (
        "2 people with postings left to rate, before their search and title filters; "
        "2 messages sent; 0 more wait until their profile has gone 30 minutes without a change"
        in caplog.messages
    )


async def test_holds_back_a_person_whose_profile_changed_in_the_last_half_hour(
    engine: AsyncEngine, dispatching: Surroundings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    posting = await add_posting(engine)
    settled = await add_person(engine, profile_age=timedelta(minutes=31))
    await add_person(engine, profile_age=timedelta(0))
    await add_person(engine, profile_age=timedelta(minutes=29))
    nothing_left = await add_person(engine, profile_age=timedelta(0))
    await mark_scored(engine, nothing_left, posting)
    await run()
    assert dispatching.queued() == [f'{{"person_id": {settled}}}']
    assert (
        "1 people with postings left to rate, before their search and title filters; "
        "1 messages sent; 2 more wait until their profile has gone 30 minutes without a change"
        in caplog.messages
    )


def test_the_pages_say_the_wait_as_it_is() -> None:
    assert timedelta(minutes=30) == SETTLED_AFTER
    components = Path(__file__).parents[2] / "frontend" / "src" / "components"
    said = "half an hour after your last change to your profile"
    assert said in (components / "wording" / "ratingStarts.ts").read_text()


async def test_a_profile_that_cannot_be_read_fails_the_run_once_everyone_else_is_queued(
    engine: AsyncEngine, dispatching: Surroundings, caplog: pytest.LogCaptureFixture
) -> None:
    await add_posting(engine)
    unreadable = await add_person(engine, {"target_titles": "ada@example.com"})
    await add_person(engine, {"target_titles": 1}, key="")  # no key, so nobody to be scored
    sound = await add_person(engine)
    with pytest.raises(RunFailed, match=r"^1 profile could not be read$"):
        await run()
    assert dispatching.queued() == [f'{{"person_id": {sound}}}']
    assert f"person {unreadable}: profile unreadable, not scored" in caplog.messages
    assert "ada@example.com" not in caplog.text


async def test_a_copy_of_a_rated_posting_on_another_board_queues_nobody(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    rated = await add_posting(engine)
    await add_posting(engine, board="another-example")
    read, unreadable = await add_person(engine), await add_person(engine)
    await mark_scored(engine, read, rated)
    await mark_scored(engine, unreadable, rated, "unreadable")  # so the copy is still to be rated
    await run()
    assert dispatching.queued() == [f'{{"person_id": {unreadable}}}']


async def test_queues_a_person_whose_search_and_title_filters_leave_out_every_posting_left(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    person = await add_person(engine)
    await add_posting(engine, title="Software Engineer Intern")
    await add_posting(engine, title="Office Coordinator")
    await run()
    assert dispatching.queued() == [f'{{"person_id": {person}}}']


async def test_queues_a_person_at_their_daily_limit(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    # Their run asks the model nothing, and still brings what their filters drop up to date.
    person = await add_person(engine)
    await add_answered(engine, person, DAILY_LIMIT)
    await add_posting(engine)
    await run()
    assert dispatching.queued() == [f'{{"person_id": {person}}}']


async def test_queues_a_person_whose_only_posting_left_is_one_they_pasted(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    rated, pasted = await add_posting(engine), await add_posting(engine, title="Pastry Chef")
    person = await add_person(engine)
    await mark_scored(engine, person, rated)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO pasted_links (person_id, source, board, external_id) "
                "SELECT :person, source, board, external_id FROM postings WHERE id = :posting"
            ),
            {"person": person, "posting": pasted},
        )
    await run()
    assert dispatching.queued() == [f'{{"person_id": {person}}}']


async def test_sends_nothing_when_the_only_posting_left_is_on_a_board_someone_else_linked(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    linker, _ = await add_person(engine), await add_person(engine)
    linked = await add_posting(engine, board="linked")
    async with engine.begin() as connection:
        await connection.execute(text("DELETE FROM settings_boards WHERE board = 'linked'"))
        await connection.execute(
            text(
                "INSERT INTO pasted_links (person_id, source, board, external_id) "
                "SELECT :person, source, board, external_id FROM postings WHERE id = :posting"
            ),
            {"person": linker, "posting": linked},
        )
    await run()
    assert dispatching.queued() == [f'{{"person_id": {linker}}}']


async def test_sends_nothing_when_every_posting_is_closed(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    await add_person(engine)
    await add_posting(engine, closed=True)
    await run()
    assert dispatching.queued() == []


async def test_sends_everyone_past_the_ten_one_request_takes(
    engine: AsyncEngine, dispatching: Surroundings
) -> None:
    await add_posting(engine)
    people = [await add_person(engine, TITLES) for _ in range(21)]
    await run()
    sent = [json.loads(body)["person_id"] for body in dispatching.queued()]
    assert sorted(sent) == people


async def test_a_queue_that_refuses_fails_the_run_without_repeating_its_answer(
    engine: AsyncEngine, dispatching: Surroundings, caplog: pytest.LogCaptureFixture
) -> None:
    await add_posting(engine)
    await add_person(engine)
    dispatching.environment.setenv("SCORING_QUEUE_URL", f"{dispatching.queue_url}-gone")
    with pytest.raises(RunFailed, match="1 of 1 message was not sent"):
        await run()
    [line] = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert line.startswith("1 messages not sent: ") and "-gone" not in line


@pytest.mark.parametrize(
    ("of_each", "said"),
    [
        (1, "1 of 1 message was not sent; 1 profile could not be read"),
        (2, "2 of 2 messages were not sent; 2 profiles could not be read"),
    ],
)
async def test_the_error_says_one_as_one_and_two_as_two(
    engine: AsyncEngine, dispatching: Surroundings, of_each: int, said: str
) -> None:
    await add_posting(engine)
    for _ in range(of_each):
        await add_person(engine)
        await add_person(engine, {"target_titles": 1})  # a profile nobody can read
    dispatching.environment.setenv("SCORING_QUEUE_URL", f"{dispatching.queue_url}-gone")
    with pytest.raises(RunFailed, match=f"^{said}$"):
        await run()


@contextmanager
def a_queue_refusing(person: int) -> Iterator[tuple[str, list[list[str]]]]:
    """A queue that takes every message but this person's, and what each request held."""
    requests: list[list[str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sent = [entry["Id"] for entry in body["Entries"]]
            requests.append(sent)
            refused = {
                "Id": str(person),
                "SenderFault": False,
                "Code": "InternalError",
                "Message": "repeats what it was sent",
            }
            answer = {
                "Successful": [
                    {"Id": each, "MessageId": each, "MD5OfMessageBody": "0" * 32}
                    for each in sent
                    if each != str(person)
                ],
                "Failed": [refused] if str(person) in sent else [],
            }
            encoded = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-amz-json-1.0")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            """Nothing: the tests' output is theirs."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    # Its own wait is half a second, which each test would then spend on stopping it.
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


async def test_one_message_not_taken_fails_the_run_after_every_other_is_sent(
    engine: AsyncEngine, dispatching: Surroundings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    await add_posting(engine)
    people = [await add_person(engine) for _ in range(12)]
    with a_queue_refusing(people[0]) as (address, requests):
        dispatching.environment.setenv("AWS_ENDPOINT_URL_SQS", address)
        with pytest.raises(RunFailed, match="1 of 12 messages was not sent"):
            await run()
    assert [len(request) for request in requests] == [10, 2]
    assert f"person {people[0]}: message not sent: InternalError" in caplog.messages
    assert "repeats what it was sent" not in caplog.text


async def add_people(engine: AsyncEngine, count: int) -> None:
    """This many people to be scored, in one statement."""
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "WITH person AS (INSERT INTO people (clerk_user_id) "
                "SELECT 'user_' || n FROM generate_series(1, :count) AS n RETURNING id), "
                "profile AS (INSERT INTO profiles (person_id, document, updated_at) "
                "SELECT id, :document, now() - interval '1 hour' FROM person) "
                "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at) "
                "SELECT id, 'anthropic', 'never opened here', 'abcd', now() FROM person"
            ),
            {"count": count, "document": json.dumps(TITLES)},
        )


@pytest.mark.parametrize("people", [10, 100])
async def test_a_run_asks_the_database_once_for_each_person_and_the_queue_once_for_ten(
    engine: AsyncEngine, dispatching: Surroundings, people: int
) -> None:
    await add_posting(engine)
    await add_people(engine, people)
    with a_queue_refusing(NOBODY) as (address, requests), statements_sent() as statements:
        dispatching.environment.setenv("AWS_ENDPOINT_URL_SQS", address)
        await run()
    # The two before ask who can be rated and whose profile changed lately, of everyone at once.
    assert len(statements) == 2 + people
    assert [len(request) for request in requests] == [10] * (people // 10)


@pytest.mark.parametrize("stored", [1_000, 10_000])
async def test_asking_what_a_person_has_left_reads_far_fewer_pages_than_there_are_postings(
    engine: AsyncEngine, dispatching: Surroundings, stored: int
) -> None:
    # A person with a tenth of the postings rated, on a hundred boards. With few
    # boards, or few ratings, PostgreSQL reads little however it is asked.
    person = await add_person(engine)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "WITH named AS (INSERT INTO settings_boards (source, board) "
                "SELECT 'greenhouse', 'board-' || n FROM generate_series(0, 99) AS n "
                "ON CONFLICT DO NOTHING), "
                "kept AS (INSERT INTO postings (source, board, external_id, title, url, "
                "source_updated_at, first_seen_at, last_seen_at, closed_at) "
                "SELECT 'greenhouse', 'board-' || n % 100, n::text, 'Engineer ' || n, "
                "'https://boards.example.com/1', now(), now(), now(), "
                "CASE WHEN n % 5 > 0 THEN now() END "
                "FROM generate_series(1, :stored) AS n RETURNING id, external_id::int AS n) "
                "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
                "SELECT :person, id, 'scored', 4, 'A match.', 'a-model' FROM kept WHERE n % 10 = 0"
            ),
            {"stored": stored, "person": person},
        )
        # Without it the case of 1,000 passes however the question is asked:
        # PostgreSQL plans for tables it has not counted.
        await connection.execute(text("ANALYZE postings, scores, settings_boards"))
    with statements_sent(holding="scores") as statements:
        await run()
    [asked] = statements

    assert await pages_read(engine, asked) < stored / 10


async def test_needs_the_queues_address(dispatching: Surroundings) -> None:
    dispatching.environment.delenv("SCORING_QUEUE_URL")
    with pytest.raises(RunFailed, match="SCORING_QUEUE_URL is required"):
        await run()
