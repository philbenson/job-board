"""A whole batch for each made-up person: only what their search reaches is sent to the model.

The model is a fake that keeps what it is sent. Each test starts from empty
tables in this module's own database, since a batch reads every open posting.
"""

import base64
import json
import logging
import secrets
from collections.abc import AsyncIterator, Iterable
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from langchain_core.language_models import LanguageModelInput
from langchain_core.runnables import RunnableLambda
from search_examples import EXAMPLES, Example, Posting
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from job_board.database import make_sessionmaker
from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.sealing import seal
from job_board.scoring.batch import BATCH_SIZE, BatchResult, score_person
from job_board.scoring.model import Rating, RatingModel

SERVICE_KEY = base64.urlsafe_b64decode(MODEL_KEY_ENCRYPTION_KEY)
START = datetime(2026, 9, 1, tzinfo=UTC)


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


async def add_person(engine: AsyncEngine, document: dict[str, Any]) -> int:
    async with engine.begin() as connection:
        person: int = (
            await connection.execute(
                text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
                {"user": f"user_{secrets.token_hex(12)}"},
            )
        ).scalar_one()
        key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
        await connection.execute(
            text("INSERT INTO profiles (person_id, document) VALUES (:person, :document)"),
            {"person": person, "document": json.dumps(document)},
        )
        await connection.execute(
            text(
                "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at) "
                "VALUES (:person, 'anthropic', :sealed, :last_four, now())"
            ),
            {
                "person": person,
                "sealed": seal(key, person, "anthropic", service_key=SERVICE_KEY),
                "last_four": key[-4:],
            },
        )
    return person


async def add_postings(engine: AsyncEngine, postings: Iterable[Posting]) -> None:
    """Open postings, each published a day after the one before it."""
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "WITH named AS (INSERT INTO settings_boards (source, board) "
                "VALUES ('greenhouse', 'example') ON CONFLICT DO NOTHING) "
                "INSERT INTO postings (source, board, external_id, title, company_name, location, "
                "url, content_html, first_published_at, source_updated_at, first_seen_at, "
                "last_seen_at) VALUES ('greenhouse', 'example', :number, :title, 'Example Co', "
                ":place, 'https://boards.example.com/1', '<p>The work.</p>', :published, now(), "
                "now(), now())"
            ),
            [
                {
                    "number": str(number),
                    "title": title,
                    "place": place,
                    "published": START + timedelta(days=number),
                }
                for number, (title, place) in enumerate(postings)
            ],
        )


async def rows(engine: AsyncEngine, sql: str) -> list[tuple[Any, ...]]:
    async with engine.connect() as connection:
        return [tuple(row) for row in await connection.execute(text(sql))]


class Listener:
    """A model factory whose model rates everything the same and counts what it is asked."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, key: str) -> nullcontext[RatingModel]:
        async def answer(messages: LanguageModelInput) -> object:
            self.calls += 1
            return Rating(score=4, reason="A close match.")

        return nullcontext(RunnableLambda(answer))


async def run(engine: AsyncEngine, person: int, model: Listener) -> BatchResult:
    return await score_person(
        engine, make_sessionmaker(engine), person, service_key=SERVICE_KEY, model_factory=model
    )


@pytest.mark.parametrize("example", EXAMPLES.values(), ids=EXAMPLES.keys())
async def test_rates_only_the_postings_a_person_searches_for(
    engine: AsyncEngine, example: Example, caplog: pytest.LogCaptureFixture
) -> None:
    person = await add_person(engine, example.document)
    # The ones outside are the newest and more than a batch holds, so one that
    # took a place in it would push out a posting the person wants.
    outside = [*example.other_titles, *example.other_places] * 3
    assert len(example.kept) <= BATCH_SIZE < len(outside)
    await add_postings(engine, [*example.kept, *outside])
    model = Listener()

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        result = await run(engine, person, model)

    rated = await rows(
        engine,
        "SELECT title, location FROM scores JOIN postings ON postings.id = posting_id",
    )
    assert sorted(rated, key=str) == sorted(example.kept, key=str)
    assert model.calls == len(example.kept)
    assert await rows(engine, "SELECT posting_id FROM dropped_postings") == []
    by_title, by_place = 3 * len(example.other_titles), 3 * len(example.other_places)
    assert (result.outside_by_title, result.outside_by_place) == (by_title, by_place)
    assert (
        f"person {person}: {len(example.kept)} rated, 0 unreadable, finished "
        f"(postings outside their search: {by_title} by title, {by_place} by place)"
    ) in caplog.messages


async def test_a_posting_the_search_no_longer_reaches_leaves_the_dropped_ones(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine, {"target_titles": ["Data Analyst"]})
    await add_postings(engine, [("Data Analyst Intern", "Remote")])
    model = Listener()
    await run(engine, person, model)
    assert await rows(engine, "SELECT kind, word FROM dropped_postings") == [("level", "intern")]

    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE profiles SET document = :document"),
            {"document": json.dumps({"target_titles": ["Office Coordinator"]})},
        )
    result = await run(engine, person, model)

    assert await rows(engine, "SELECT kind, word FROM dropped_postings") == []
    assert (result.outside_by_title, model.calls) == (1, 0)
