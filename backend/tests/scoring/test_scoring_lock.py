"""The lock that keeps two batches of one person apart, and what a batch does without it."""

import logging
from contextlib import nullcontext
from datetime import timedelta

import pytest
from langchain_core.language_models import LanguageModelInput
from langchain_core.runnables import RunnableLambda
from planted_batches import (
    SERVICE_KEY,
    START,
    add_person,
    add_posting,
    end_the_locks_session,
    scores_of,
    unrated_of,
)
from planted_batches import engine as engine
from scripted_ratings import GOOD, UNREADABLE, Fake, run, status_error
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.database import make_sessionmaker
from job_board.scoring import batch
from job_board.scoring.batch import LOCK_CLASS, BatchResult, score_everyone
from job_board.scoring.model import Rating, RatingModel

TRY_LOCK = text("SELECT pg_try_advisory_lock(:lock_class, :id)")
UNLOCK = text("SELECT pg_advisory_unlock(:lock_class, :id)")


async def test_skips_a_person_whose_batch_another_run_holds(
    engine: AsyncEngine, module_database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    person = await add_person(engine)
    await add_posting(engine)
    holder = create_engine(module_database_url)
    fake = Fake(GOOD)
    with holder.connect() as connection:
        assert connection.execute(TRY_LOCK, {"lock_class": LOCK_CLASS, "id": person}).scalar()
        result = await run(engine, person, fake)
        connection.execute(UNLOCK, {"lock_class": LOCK_CLASS, "id": person})
    holder.dispose()

    assert result == BatchResult(person, rated=0, unreadable=0, end="locked")
    assert fake.keys == [] and await scores_of(engine, person) == []
    assert f"person {person}: 0 rated, 0 unreadable, locked" in caplog.messages


async def test_lets_go_of_the_lock_when_the_batch_ends(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    await run(engine, person, Fake(status_error(500)))
    other = create_engine(module_database_url)
    with other.connect() as connection:
        taken = connection.execute(TRY_LOCK, {"lock_class": LOCK_CLASS, "id": person})
        assert taken.scalar() is True
    other.dispose()


async def test_takes_its_lock_in_the_two_key_space_leaving_the_one_key_space_free(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    holder = create_engine(module_database_url)
    seen: list[tuple[int, int, int]] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            with holder.connect() as probe:
                seen.extend(
                    (row[0], row[1], row[2])
                    for row in probe.execute(
                        text(
                            "SELECT classid::bigint, objid::bigint, objsubid FROM pg_locks "
                            "WHERE locktype = 'advisory' AND granted AND database = "
                            # Every database on the server numbers its people alike.
                            "(SELECT oid FROM pg_database WHERE datname = current_database())"
                        )
                    )
                )
            return GOOD

        return nullcontext(RunnableLambda(answer))

    with holder.connect() as connection:
        # Someone else's one-key lock on the same number does not hold scoring up.
        assert connection.execute(text("SELECT pg_try_advisory_lock(:id)"), {"id": person}).scalar()
        result = await run(engine, person, factory)
        connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": person})
    holder.dispose()

    assert result.end == "finished"
    assert (LOCK_CLASS, person, 2) in seen


async def test_a_session_that_does_not_hold_the_lock_is_told_apart_and_ended(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    """A pooler that shares sessions between its clients can answer from another one."""
    person = await add_person(engine)
    async with engine.connect() as holder, engine.connect() as another:
        await holder.execute(TRY_LOCK, {"lock_class": LOCK_CLASS, "id": person})
        # Private names, since `score_person` opens the lock's session itself and takes none.
        assert await batch._still_locked(holder, person)  # noqa: SLF001 (given the session)
        assert not await batch._still_locked(another, person)  # noqa: SLF001 (given the session)

        await batch._unlock(another, person)  # noqa: SLF001 (given the session)
        assert another.invalidated
        await batch._unlock(holder, person)  # noqa: SLF001 (given the session)
        assert not holder.invalidated

    assert [(record.levelname, record.message) for record in caplog.records] == [
        ("ERROR", f"person {person}: the lock was not held at its release")
    ]


async def test_a_session_that_does_not_hold_the_lock_asks_for_no_rating(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    fake = Fake(GOOD)
    async with engine.connect() as holder, engine.connect() as another:
        await holder.execute(TRY_LOCK, {"lock_class": LOCK_CLASS, "id": person})
        # Private names, since `score_person` opens the lock's session itself and takes none.
        with pytest.raises(batch._Stopped, match="lost-the-lock"):  # noqa: SLF001 (caught in batch)
            await batch._rate_batch(  # noqa: SLF001 (given the session)
                another,
                make_sessionmaker(engine),
                person,
                batch._Tally(),  # noqa: SLF001 (what it counts in)
                service_key=SERVICE_KEY,
                model_factory=fake,
                time_left=None,
            )
    assert fake.calls == 0
    assert await unrated_of(engine, person) == []


async def test_stops_a_batch_whose_lock_was_lost_and_goes_on_to_the_next_person(
    engine: AsyncEngine, module_database_url: str
) -> None:
    first, second = await add_person(engine), await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    asked: list[int] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            asked.append(len(asked))
            if len(asked) == 1:  # the first person's first posting
                end_the_locks_session(module_database_url, first)
            return GOOD

        return nullcontext(RunnableLambda(answer))

    results = await score_everyone(
        engine, make_sessionmaker(engine), service_key=SERVICE_KEY, model_factory=factory
    )

    assert results[0] == BatchResult(first, 0, 0, "stopped", "lost-the-lock")
    assert results[1] == BatchResult(second, 2, 0, "finished")
    assert await scores_of(engine, first) == []
    assert len(await scores_of(engine, second)) == 2


async def test_a_batch_whose_lock_was_lost_at_a_posting_passed_over_asks_for_no_other(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    asked: list[int] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            asked.append(len(asked))
            end_the_locks_session(module_database_url, person)
            raise status_error(400)

        return nullcontext(RunnableLambda(answer))

    result = await run(engine, person, factory)
    assert (result.end, result.reason) == ("stopped", "lost-the-lock")
    assert len(asked) == 1  # the second would have been paid for and not recorded


async def test_a_look_at_the_key_that_fails_is_told_from_a_lost_lock(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = await add_person(engine)
    await add_posting(engine)
    monkeypatch.setattr(batch, "still_saved_row", lambda *_: (text("no_such_column"),))
    fake = Fake(GOOD)
    result = await run(engine, person, fake)
    assert (result.end, result.reason) == ("stopped", "unexpected: ProgrammingError")
    assert fake.calls == 0


async def test_holds_no_transaction_open_while_the_model_answers(
    engine: AsyncEngine, module_database_url: str
) -> None:
    person = await add_person(engine)
    for _ in range(2):
        await add_posting(engine)
    probe = create_engine(module_database_url, isolation_level="AUTOCOMMIT")
    seen: list[int] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> Rating:
            with probe.connect() as connection:
                seen.append(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname = "
                            "current_database() AND state LIKE 'idle in transaction%'"
                        )
                    ).scalar_one()
                )
            return GOOD

        return nullcontext(RunnableLambda(answer))

    await run(engine, person, factory)
    probe.dispose()
    assert seen == [0, 0]


async def test_writes_down_each_answer_before_it_asks_for_the_next(engine: AsyncEngine) -> None:
    """So a run that is killed between two requests forgets none that it may have paid for."""
    person = await add_person(engine)
    refused, rated, unreadable, unanswered, _ = [
        await add_posting(engine, seen=START - timedelta(n)) for n in range(5)
    ]
    replies = iter([status_error(400), GOOD, UNREADABLE, status_error(500), GOOD])
    written: list[object] = []

    def factory(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> object:
            written.append((await unrated_of(engine, person), await scores_of(engine, person)))
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

        return nullcontext(RunnableLambda(answer))

    await run(engine, person, factory)
    refusal, silence = (refused, "refused-400", True), (unanswered, "server-error", True)
    good, bad = (rated, "scored", 4), (unreadable, "unreadable", None)
    assert written == [
        ([], []),
        ([refusal], []),
        ([refusal], [good]),
        ([refusal], [good, bad]),
        ([refusal, silence], [good, bad]),
    ]
