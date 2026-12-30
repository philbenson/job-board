"""The daily limit: what counts toward it, and what a batch does once it is reached."""

import logging
import re
from datetime import timedelta

import anthropic
import pytest
from planted_batches import (
    START,
    a_day_later,
    add_answered,
    add_person,
    add_posting,
    add_postings,
    end_the_locks_session,
    scores_of,
    unrated_of,
)
from planted_batches import engine as engine
from repository_paths import REPOSITORY
from scripted_ratings import (
    GOOD,
    UNREADABLE,
    Fake,
    blocked_error,
    connection_error,
    run,
    status_error,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.postings.unrated_requests import WINDOW
from job_board.providers.failed_requests import UnreadableReply
from job_board.scoring import batch
from job_board.scoring.batch import BATCH_SIZE, BatchResult
from job_board.scoring.daily_limit import DAILY_LIMIT


def test_the_model_key_page_names_the_hours_the_daily_limit_counts_over() -> None:
    """The limit itself the page is told, by ``GET /model-providers``."""
    components = REPOSITORY / "frontend" / "src" / "components"
    words = components / "modelKey" / "modelKeyWords.ts"
    said = re.findall(r"rates up to .+ new postings for you in any (\d+) hours", words.read_text())
    assert said == [str(WINDOW // timedelta(hours=1))]


async def test_batches_back_to_back_stop_at_the_daily_limit(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_postings(engine, DAILY_LIMIT + 30)
    fake = Fake(GOOD, UNREADABLE, GOOD)  # an unreadable reply was paid for too
    full = DAILY_LIMIT // BATCH_SIZE
    ends = [(await run(engine, person, fake)).end for _ in range(full + 2)]
    assert ends == ["finished"] * full + ["daily limit reached"] * 2
    assert fake.calls == len(await scores_of(engine, person)) == DAILY_LIMIT


async def test_the_last_batch_before_the_daily_limit_rates_only_what_is_left(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    await add_answered(engine, person, DAILY_LIMIT - 3)
    await add_postings(engine, 5)
    assert await run(engine, person, Fake(GOOD)) == BatchResult(person, 3, 0, "finished")
    assert (await run(engine, person, Fake(GOOD))).end == "daily limit reached"


@pytest.mark.parametrize(
    "failing",
    [
        connection_error(anthropic.APITimeoutError),
        connection_error(anthropic.APIConnectionError),
        status_error(500),
        status_error(400),
        UnreadableReply("TypeError"),
        RuntimeError("no such thing"),
    ],
    ids=["timeout", "connection", "500", "400", "unreadable", "unforeseen"],
)
async def test_a_request_that_brought_no_rating_counts_toward_the_daily_limit(
    engine: AsyncEngine, failing: Exception
) -> None:
    person = await add_person(engine)
    await add_answered(engine, person, DAILY_LIMIT - 5)
    await add_postings(engine, 30)
    fake = Fake(failing)
    ends = [(await run(engine, person, fake)).end for _ in range(7)]
    assert fake.calls == 5
    assert ends[-1] == "daily limit reached"
    await a_day_later(engine)
    assert (await run(engine, person, Fake(GOOD))).rated == 5
    # What says nothing of today any more is not kept.
    assert await unrated_of(engine, person) == []


@pytest.mark.parametrize(
    ("refusal", "reason"),
    [
        (status_error(429), "rate-limited"),
        (status_error(404), "model-not-found"),
        (status_error(409), "refused-409"),
        (blocked_error(403), "blocked-403"),
    ],
    ids=["rate-limited", "model-not-found", "409", "blocked"],
)
async def test_a_day_of_refusals_before_any_answer_takes_nothing_from_the_daily_limit(
    engine: AsyncEngine, refusal: Exception, reason: str
) -> None:
    person = await add_person(engine)
    await add_postings(engine, BATCH_SIZE + 5)
    fake = Fake(refusal)
    a_days_runs = DAILY_LIMIT + 5  # more than the schedule's 96, as when messages come again
    ends = {(await run(engine, person, fake)).reason for _ in range(a_days_runs)}
    assert (ends, fake.calls) == ({reason}, a_days_runs)
    assert await unrated_of(engine, person) == []
    assert (await run(engine, person, Fake(GOOD))).rated == BATCH_SIZE


async def test_a_reply_that_came_after_the_lock_was_lost_counts_too(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    posting = await add_posting(engine)
    lost = Fake(GOOD, meanwhile=lambda: end_the_locks_session(module_database_url, person))
    assert (await run(engine, person, lost)).reason == "lost-the-lock"
    assert await unrated_of(engine, person) == [(posting, "lost-the-lock", False)]
    assert (await run(engine, person, Fake(GOOD))).rated == 1


async def test_a_rating_the_database_will_not_take_counts_and_its_fault_is_the_one_reported(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(*_: object) -> None:
        raise ArithmeticError("no such column")

    # A private name, since nothing a caller passes can make this one insert fail.
    monkeypatch.setattr(batch, "_record", refuse)
    person = await add_person(engine)
    posting = await add_posting(engine)
    assert (await run(engine, person, Fake(GOOD))).reason == "unexpected: ArithmeticError"
    assert await unrated_of(engine, person) == [(posting, "not-recorded", False)]


async def test_a_rating_no_table_takes_reports_the_fault_of_the_rating(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(*_: object, **__: object) -> None:
        raise ArithmeticError("no such column")

    async def refuse_the_row_too(*_: object, **__: object) -> None:
        raise ConnectionError("no database")

    # A private name, since nothing a caller passes can make this one insert fail.
    monkeypatch.setattr(batch, "_record", refuse)
    monkeypatch.setattr(batch, "keep_unrated", refuse_the_row_too)
    person = await add_person(engine)
    await add_posting(engine)
    assert (await run(engine, person, Fake(GOOD))).reason == "unexpected: ArithmeticError"


async def test_the_daily_limit_is_each_persons_own(engine: AsyncEngine) -> None:
    first, second = await add_person(engine), await add_person(engine)
    await add_answered(engine, first, DAILY_LIMIT)
    await add_posting(engine)
    assert (await run(engine, first, Fake(GOOD))).end == "daily limit reached"
    assert (await run(engine, second, Fake(GOOD))).rated == 1


async def test_a_posting_answered_a_day_ago_no_longer_counts(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_answered(engine, person, 2, hours_ago=24)
    await add_answered(engine, person, DAILY_LIMIT - 2, hours_ago=23)
    await add_postings(engine, 5)
    assert (await run(engine, person, Fake(GOOD))).rated == 2


async def test_at_the_daily_limit_no_model_is_asked_and_the_drops_are_still_recorded(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    person = await add_person(engine)
    await add_answered(engine, person, DAILY_LIMIT)
    await add_posting(engine)
    intern = await add_posting(engine, title="Software Engineer Intern")
    fake = Fake(GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(person, 0, 0, "daily limit reached")
    assert not result.failed
    assert (fake.keys, fake.calls) == ([], 0)
    async with engine.connect() as connection:
        dropped = await connection.scalars(
            text("SELECT posting_id FROM dropped_postings WHERE person_id = :person"),
            {"person": person},
        )
        assert list(dropped) == [intern]
    assert caplog.records[-1].levelno == logging.INFO
    assert caplog.messages[-1] == f"person {person}: 0 rated, 0 unreadable, daily limit reached"


async def test_a_pasted_posting_counts_and_takes_the_first_of_what_is_left(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    await add_answered(engine, person, DAILY_LIMIT - 1)
    pasted = await add_posting(engine, title="Pastry Chef", published=START - timedelta(days=9))
    newest = await add_posting(engine)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO pasted_links (person_id, source, board, external_id) "
                "SELECT :person, source, board, external_id FROM postings WHERE id = :posting"
            ),
            {"person": person, "posting": pasted},
        )
    assert (await run(engine, person, Fake(GOOD))).rated == 1
    rated = [posting for posting, _, _ in await scores_of(engine, person)]
    assert pasted in rated and newest not in rated
    assert (await run(engine, person, Fake(GOOD))).end == "daily limit reached"
