"""The key a batch asks on: opened from its seal, and given up once it is no longer the person's."""

import asyncio
import logging
import secrets
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

import anthropic
import httpx2
import pytest
from langchain_core.language_models import LanguageModelInput
from langchain_core.runnables import RunnableLambda
from planted_batches import (
    SERVICE_KEY,
    add_person,
    add_posting,
    add_postings,
    deletes,
    failure_of,
    new_key,
    scores_of,
)
from planted_batches import engine as engine
from scripted_ratings import GOOD, UNREADABLE, Fake, connection_error, rating_error, run
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from table_rows import run as sql
from waiting_sessions import until_waiting

from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.sealing import seal
from job_board.scoring.batch import BatchResult
from job_board.scoring.model import RatingModel

# The sealed key


async def test_gives_the_model_the_persons_own_key(engine: AsyncEngine) -> None:
    key = new_key()
    person = await add_person(engine, key=key)
    await add_posting(engine)
    fake = Fake(GOOD)
    await run(engine, person, fake)
    assert fake.keys == [key]


OTHER_SERVICE_KEY = secrets.token_bytes(32)


@pytest.mark.parametrize(
    "sealed",
    [
        lambda key, who: seal(key, who, "anthropic", service_key=OTHER_SERVICE_KEY),
        lambda key, who: b"\x01",
    ],
    ids=["another-service-key", "too-short-to-name-one"],
)
async def test_skips_a_key_not_sealed_with_this_service_key(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture, sealed: Callable[[str, int], bytes]
) -> None:
    caplog.set_level(logging.INFO)
    person = await add_person(engine, sealed=sealed)
    await add_posting(engine)
    fake = Fake(GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(
        person, rated=0, unreadable=0, end="skipped", reason="not-sealed-with-this-service-key"
    )
    assert fake.keys == []
    assert await failure_of(engine, person) == (None, False)
    [line] = [record for record in caplog.records if f"person {person}:" in record.getMessage()]
    assert "skipped" in line.getMessage()
    assert line.levelno == logging.WARNING  # a service key that differs is the operator's to fix


def damaged(sealed: bytes) -> bytes:
    """The seal with its last byte changed. A fixed byte there is, now and then, the one it had."""
    return sealed[:-1] + bytes([sealed[-1] ^ 1])


@pytest.mark.parametrize(
    "sealed",
    [
        lambda key, who: seal(key, who + 1, "anthropic", service_key=SERVICE_KEY),
        lambda key, who: damaged(seal(key, who, "anthropic", service_key=SERVICE_KEY)),
    ],
    ids=["another-person", "tampered"],
)
async def test_stops_on_a_key_that_will_not_open(
    engine: AsyncEngine, sealed: Callable[[str, int], bytes]
) -> None:
    person = await add_person(engine, sealed=sealed)
    await add_posting(engine)
    fake = Fake(GOOD)
    result = await run(engine, person, fake)

    assert result == BatchResult(person, rated=0, unreadable=0, end="stopped", reason="unopenable")
    assert fake.keys == []
    assert await failure_of(engine, person) == (None, False)


@pytest.mark.parametrize(
    ("error_body", "reason"),
    [
        (
            {"type": "invalid_request_error", "details": {"error_code": "spend_limit_reached"}},
            "refused-400 (invalid_request_error, spend_limit_reached)",
        ),
        ({"type": "invalid_request_error"}, "refused-400 (invalid_request_error)"),
        ({"type": "not a code: it says something"}, "refused-400"),
        (
            {"type": "invalid_request_error", "details": {"error_code": "Spend Limit!"}},
            "refused-400 (invalid_request_error)",
        ),
    ],
    ids=["type-and-code", "type", "free-text-type", "free-text-code"],
)
async def test_names_an_unlisted_refusal_by_its_codes_never_its_message(
    engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
    error_body: dict[str, Any],
    reason: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    # A service built earlier in the run sets its own loggers to info, dropping their debug lines.
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    person = await add_person(engine)
    for _ in range(2):  # the first refused is passed over, the second stops the batch
        await add_posting(engine)
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {**error_body, "message": "a sentence that names things"}}
    refusal = anthropic.BadRequestError(
        "a sentence that names things",
        response=httpx2.Response(400, request=request, json=body),
        body=body,
    )
    result = await run(engine, person, Fake(refusal))

    assert result == BatchResult(person, 0, 0, "stopped", reason, refused=1)
    assert caplog.messages[-1] == (
        f"person {person}: 0 rated, 0 unreadable, 1 refused, stopped: {reason}"
    )
    assert sum(line.endswith(f": passed over: {reason}") for line in caplog.messages) == 1
    assert "names things" not in caplog.text
    assert await failure_of(engine, person) == (None, False)


# A key that stops being the person's while the batch runs


@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM model_keys WHERE person_id = :person",
        "UPDATE model_keys SET sealed_key = :other WHERE person_id = :person",
        "UPDATE model_keys SET failure = 'rejected', failed_at = now() WHERE person_id = :person",
    ],
    ids=["removed", "replaced", "failed"],
)
async def test_no_rating_starts_on_a_key_that_is_no_longer_the_persons(
    engine: AsyncEngine, change: str
) -> None:
    person = await add_person(engine)
    await add_postings(engine, 4)
    replacement = new_key()
    other = seal(replacement, person, "anthropic", service_key=SERVICE_KEY)
    asked: list[str] = []

    def changing(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> object:
            asked.append(key)
            if len(asked) == 2:  # with the batch's second request out
                given = (
                    {"person": person, "other": other} if ":other" in change else {"person": person}
                )
                async with engine.begin() as connection:
                    await connection.execute(text(change), given)
            return GOOD

        return nullcontext(RunnableLambda(answer))

    result = await run(engine, person, changing)

    # The request already sent cannot be called back, so its answer is kept.
    assert result == BatchResult(person, 2, 0, "skipped", "key-changed")
    assert not result.failed
    assert len(asked) == len(await scores_of(engine, person)) == 2

    again = await run(engine, person, changing)
    if ":other" in change:
        assert (again.rated, asked[2:]) == (2, [replacement] * 2)
    else:
        assert (again.end, len(asked)) == ("skipped", 2)


async def test_a_key_that_changed_hides_no_request_that_got_no_answer(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    await add_postings(engine, 2)
    asked: list[str] = []

    def removed_while_asked(key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> object:
            asked.append(key)
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM model_keys WHERE person_id = :person"), {"person": person}
                )
            raise connection_error(anthropic.APITimeoutError)

        return nullcontext(RunnableLambda(answer))

    result = await run(engine, person, removed_while_asked)
    assert result == BatchResult(person, 0, 0, "stopped", "timed-out")
    assert len(asked) == 1


# A person deleted while their batch runs


@pytest.mark.parametrize(
    "reply",
    [
        GOOD,
        UNREADABLE,
        rating_error(400),
        rating_error(401),
        connection_error(anthropic.APITimeoutError),
        connection_error(anthropic.APIConnectionError),
    ],
    ids=["rated", "unreadable", "posting-refused", "key-refused", "no-answer", "connection-lost"],
)
async def test_a_person_deleted_while_the_model_answers_ends_their_batch_and_fails_nothing(
    engine: AsyncEngine, module_database_url: str, caplog: pytest.LogCaptureFixture, reply: object
) -> None:
    person = await add_person(engine)
    other = await add_person(engine)
    await add_postings(engine, 3)
    fake = Fake(reply, meanwhile=deletes(module_database_url, person))

    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    result = await run(engine, person, fake)

    assert (result.end, result.reason, result.failed) == ("person gone", None, False)
    assert (result.rated, result.unreadable) == (0, 0)
    assert fake.calls == 1  # nothing more is sent of a person who is gone
    assert await scores_of(engine, person) == []
    assert await failure_of(engine, other) == (None, False)
    last = caplog.records[-1]
    assert last.levelno == logging.INFO
    assert last.getMessage().endswith("person gone")


async def test_a_batch_that_meets_a_deletion_waits_for_it_and_blocks_nothing(
    engine: AsyncEngine, module_database_url: str
) -> None:
    # Picking a batch deletes the drops that no longer hold and adds the new
    # ones. Were it to delete the first before it waits for the person's row,
    # each would hold what the other waits for, and the database would end one.
    person = await add_person(engine)
    no_longer_dropped = await add_posting(engine)
    await add_posting(engine, title="Software Engineer Intern")
    sql(
        module_database_url,
        "INSERT INTO dropped_postings (person_id, posting_id, kind, word) "
        "VALUES (:person, :posting, 'level', 'intern')",
        person=person,
        posting=no_longer_dropped,
    )
    fake = Fake(GOOD)
    async with engine.connect() as deletion:
        # Shorter than the second after which the database would end one of the two.
        await deletion.execute(text("SET LOCAL lock_timeout = '500ms'"))
        await deletion.execute(
            text("SELECT id FROM people WHERE id = :person FOR UPDATE"), {"person": person}
        )
        batch = asyncio.create_task(run(engine, person, fake))
        await until_waiting(module_database_url, deletion)
        await deletion.execute(text("DELETE FROM people WHERE id = :person"), {"person": person})
        await deletion.commit()

    assert (await batch).end == "person gone"
    assert fake.calls == 0
