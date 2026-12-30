"""People with postings waiting to be rated, and what a batch left of them.

``engine`` empties the tables of its file's own database first, since a batch reads
every open posting.
"""

import base64
import json
import secrets
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from table_rows import run as sql

from job_board.model_key.sealing import seal
from job_board.providers.anthropic import MODEL as CHECK_MODEL
from job_board.scoring.batch import LOCK_CLASS

SERVICE_KEY = base64.urlsafe_b64decode(MODEL_KEY_ENCRYPTION_KEY)
TITLES = {"target_titles": ["Staff Engineer", "Platform Lead"]}
RULE = "Nothing in advertising, however the posting words it."
WHOLE_PROFILE = {
    **TITLES,
    "places": {
        "remote_ok": True,
        "offices": [],
        "states": ["MA"],
        "will_relocate": False,
        "relocate_for": [],
    },
    "pay": {"floor_usd": 150000, "ask_usd": 180000},
    "deal_breakers": {"industries": ["Gambling"], "company_sizes": [], "no_agencies": True},
    "own_rules": {"rules": [RULE]},
}
START = datetime(2026, 9, 1, tzinfo=UTC)


def new_key() -> str:
    return f"sk-ant-api03-{secrets.token_urlsafe(48)}"


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


async def add_person(
    engine: AsyncEngine,
    document: dict[str, Any] | None = TITLES,
    *,
    key: str | None = None,
    provider: str = "anthropic",
    failure: str | None = None,
    sealed: Callable[[str, int], bytes] | None = None,
    profile_age: timedelta = timedelta(hours=1),
) -> int:
    """A person with this profile document (None: no profile row) and a sealed key.

    The profile was last saved ``profile_age`` ago, by default long enough for dispatch.
    ``key`` defaults to a fresh one; pass ``sealed`` to seal it some other way.
    Pass ``key=""`` for a person with no key at all.
    """
    async with engine.begin() as connection:
        person: int = (
            await connection.execute(
                text("INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id"),
                {"user": f"user_{secrets.token_hex(12)}"},
            )
        ).scalar_one()
        if document is not None:
            await connection.execute(
                text(
                    "INSERT INTO profiles (person_id, document, updated_at) "
                    "VALUES (:person, :document, now() - CAST(:age AS interval))"
                ),
                {"person": person, "document": json.dumps(document), "age": profile_age},
            )
        if key != "":
            plain = key or new_key()
            sealed_key = (
                sealed(plain, person)
                if sealed
                else seal(plain, person, provider, service_key=SERVICE_KEY)
            )
            await connection.execute(
                text(
                    "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, "
                    "checked_at, failure, failed_at) VALUES (:person, :provider, :sealed, "
                    ":last_four, now(), CAST(:failure AS text), CASE WHEN CAST(:failure AS text) "
                    "IS NOT NULL THEN now() END)"
                ),
                {
                    "person": person,
                    "provider": provider,
                    "sealed": sealed_key,
                    "last_four": plain[-4:],
                    "failure": failure,
                },
            )
    return person


async def add_posting(
    engine: AsyncEngine,
    *,
    published: datetime | None = START,
    seen: datetime = START,
    closed: bool = False,
    company: str | None = "Example Co",
    content: str | None = "<p>Build the platform.</p>",
    title: str = "Staff Engineer",
    workplace: str | None = None,
    pay: str | None = None,
    level: str | None = None,
    board: str = "example",
) -> int:
    async with engine.begin() as connection:
        posting: int = (
            await connection.execute(
                text(
                    "WITH named AS (INSERT INTO settings_boards (source, board) "
                    "VALUES ('greenhouse', :board) ON CONFLICT DO NOTHING) "
                    "INSERT INTO postings (source, board, external_id, title, company_name, "
                    "location, url, content_html, first_published_at, source_updated_at, "
                    "first_seen_at, last_seen_at, workplace, pay_summary, source_level, closed_at) "
                    "VALUES ('greenhouse', :board, "
                    ":external, :title, :company, 'Remote', "
                    "'https://boards.example.com/1', :content, :published, :seen, :seen, :fetched, "
                    ":workplace, :pay, :level, "
                    "CASE WHEN :closed THEN now() END) RETURNING id"
                ),
                {
                    "board": board,
                    "external": str(secrets.randbelow(10**12)),
                    "title": title,
                    "company": company,
                    "content": content,
                    "published": published,
                    "seen": seen,
                    # One fetch of a board sees all its open postings at once.
                    "fetched": START + timedelta(days=1),
                    "closed": closed,
                    "workplace": workplace,
                    "pay": pay,
                    "level": level,
                },
            )
        ).scalar_one()
    return posting


async def add_postings(engine: AsyncEngine, count: int) -> None:
    """This many open postings more, each a job of its own, older than ``add_posting``'s."""
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "WITH named AS (INSERT INTO settings_boards (source, board) "
                "VALUES ('greenhouse', 'many') ON CONFLICT DO NOTHING) "
                "INSERT INTO postings (source, board, external_id, title, company_name, url, "
                "first_published_at, source_updated_at, first_seen_at, last_seen_at) "
                "SELECT 'greenhouse', 'many', n::text, 'Staff Engineer', 'Example ' || n, "
                "'https://boards.example.com/1', :old, :old, :old, :old "
                "FROM generate_series(1, :count) AS n"
            ),
            {"old": START - timedelta(days=1), "count": count},
        )


async def add_answered(engine: AsyncEngine, person: int, count: int, hours_ago: int = 1) -> None:
    """This many postings answered for the person, closed since, half of them unreadable."""
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "WITH closed AS (INSERT INTO postings (source, board, external_id, title, url, "
                "source_updated_at, first_seen_at, last_seen_at, closed_at) "
                "SELECT 'greenhouse', :board, n::text, 'Staff Engineer', "
                "'https://boards.example.com/1', now(), now(), now(), now() "
                "FROM generate_series(1, :count) AS n "
                "RETURNING id, external_id::int % 2 = 0 AS good) "
                "INSERT INTO scores "
                "(person_id, posting_id, outcome, score, reason, model, scored_at) "
                "SELECT :person, id, CASE WHEN good THEN 'scored' ELSE 'unreadable' END, "
                "CASE WHEN good THEN 4 END, CASE WHEN good THEN 'A match.' END, :model, "
                "now() - make_interval(hours => :hours) FROM closed"
            ),
            {
                "board": f"answered-{secrets.token_hex(4)}",
                "count": count,
                "person": person,
                "model": CHECK_MODEL,
                "hours": hours_ago,
            },
        )


async def scores_of(engine: AsyncEngine, person: int) -> list[tuple[int, str, int | None]]:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT posting_id, outcome, score, reason, model FROM scores "
                "WHERE person_id = :person ORDER BY id"
            ),
            {"person": person},
        )
        result = []
        for posting, outcome, score, reason, model in rows:
            assert model == CHECK_MODEL
            assert (reason is not None) == (outcome == "scored")
            result.append((posting, outcome, score))
        return result


async def unrated_of(engine: AsyncEngine, person: int) -> list[tuple[int, str, bool]]:
    """The person's requests that brought no rating: each posting, why, and whether it waits."""
    async with engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT posting_id, reason, posting_waits FROM unrated_requests "
                "WHERE person_id = :person ORDER BY id"
            ),
            {"person": person},
        )
        return [(posting, reason, waits) for posting, reason, waits in rows]


async def a_day_later(engine: AsyncEngine) -> None:
    """A day goes by for every request that brought no rating."""
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE unrated_requests SET asked_at = asked_at - interval '24 hours'")
        )


async def failure_of(engine: AsyncEngine, person: int) -> tuple[str | None, bool]:
    """The key's failure, and whether its time is set."""
    async with engine.connect() as connection:
        failure, failed_at = (
            await connection.execute(
                text("SELECT failure, failed_at FROM model_keys WHERE person_id = :person"),
                {"person": person},
            )
        ).one()
    return failure, failed_at is not None


async def stop_of(engine: AsyncEngine, person: int) -> tuple[str | None, bool]:
    """Why scoring last stopped, as kept beside the key, and whether its time is set."""
    async with engine.connect() as connection:
        stopped, stopped_at = (
            await connection.execute(
                text(
                    "SELECT scoring_stopped, scoring_stopped_at FROM model_keys "
                    "WHERE person_id = :person"
                ),
                {"person": person},
            )
        ).one()
    return stopped, stopped_at is not None


def deletes(database_url: str, person: int) -> Callable[[], None]:
    """Everything kept of the person goes, as when they delete it from the page."""

    def delete() -> None:
        sql(database_url, "DELETE FROM people WHERE id = :person", person=person)

    return delete


def end_the_locks_session(database_url: str, person: int) -> None:
    killer = create_engine(database_url)
    with killer.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_locks WHERE "
                "locktype = 'advisory' AND classid = :lock_class AND objid = :id "
                "AND objsubid = 2 AND database = "
                # Every database on the server numbers its people alike.
                "(SELECT oid FROM pg_database WHERE datname = current_database())"
            ),
            {"lock_class": LOCK_CLASS, "id": person},
        )
    killer.dispose()
