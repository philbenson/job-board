"""Picking a batch: which open postings are kept, in what order, and the record of the dropped.

Each test starts from empty tables in this module's own database, since a
selection reads every open posting.
"""

import secrets
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from job_board.database import make_sessionmaker
from job_board.profiles import Profile
from job_board.scoring.selection import select_batch

START = datetime(2026, 9, 1, 12, tzinfo=UTC)
PROFILE = Profile(target_titles=["Staff Engineer"])


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


async def run(engine: AsyncEngine, sql: str, **values: Any) -> Sequence[Row[Any]]:
    async with engine.begin() as connection:
        result = await connection.execute(text(sql), values)
        return result.all() if result.returns_rows else []


async def add_person(engine: AsyncEngine, *own_words: str) -> int:
    rows = await run(
        engine,
        "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id",
        user=f"user_{secrets.token_hex(12)}",
    )
    person: int = rows[0][0]
    if own_words:
        await set_words(engine, person, *own_words)
    return person


async def set_words(engine: AsyncEngine, person: int, *own_words: str) -> None:
    await run(
        engine,
        "INSERT INTO filter_words (person_id, words) VALUES (:person, :words) "
        "ON CONFLICT (person_id) DO UPDATE SET words = excluded.words",
        person=person,
        words=list(own_words),
    )


async def add_posting(
    engine: AsyncEngine, title: str, day: int = 0, source: str = "greenhouse"
) -> int:
    """An open posting, published this many days after the start."""
    rows = await run(
        engine,
        "INSERT INTO postings (source, board, external_id, title, company_name, location, url, "
        "content_html, first_published_at, source_updated_at, first_seen_at, last_seen_at) "
        "VALUES (:source, 'example', :external, :title, 'Example Co', 'Remote', "
        "'https://boards.example.com/1', :content, :published, now(), now(), now()) RETURNING id",
        source=source,
        external=str(secrets.randbelow(10**12)),
        title=title,
        content=f"<p>About {title}</p>",
        published=START + timedelta(days=day),
    )
    posting: int = rows[0][0]
    return posting


async def select(
    engine: AsyncEngine, person: int, limit: int = 25, profile: Profile = PROFILE
) -> list[int]:
    """The ids of one selection's batch, its drops recorded."""
    async with make_sessionmaker(engine)() as session, session.begin():
        return [posting.id for posting in await select_batch(session, person, profile, limit)]


async def dropped(engine: AsyncEngine, person: int) -> dict[int, tuple[str, str]]:
    rows = await run(
        engine,
        "SELECT posting_id, kind, word FROM dropped_postings WHERE person_id = :person",
        person=person,
    )
    return {row.posting_id: (row.kind, row.word) for row in rows}


async def test_a_dropped_posting_gives_its_place_to_the_next_one(engine: AsyncEngine) -> None:
    person = await add_person(engine, "sales")
    oldest = await add_posting(engine, "Platform Engineer", day=0)
    middle = await add_posting(engine, "Staff Engineer, Sales", day=1)
    sales = await add_posting(engine, "Sales Engineer", day=2)
    newest = await add_posting(engine, "Backend Engineer", day=3)
    # Past the batch's end, and still recorded: every open posting is judged.
    intern = await add_posting(engine, "Engineering Intern", day=-1)

    assert await select(engine, person, limit=2) == [newest, middle]
    assert await dropped(engine, person) == {
        sales: ("word", "sales"),
        intern: ("level", "intern"),
    }
    assert await select(engine, person, limit=3) == [newest, middle, oldest]


async def test_a_job_whose_first_board_is_dropped_is_rated_by_its_second(
    engine: AsyncEngine,
) -> None:
    # One job, its title written two ways: only the first names sales in the role.
    person = await add_person(engine, "sales")
    first = await add_posting(engine, "Engineer Sales", source="ashby")
    second = await add_posting(engine, "Engineer, Sales", source="greenhouse")
    await add_posting(engine, "Engineer, Sales", source="lever")

    assert await select(engine, person) == [second]
    assert await dropped(engine, person) == {first: ("word", "sales")}


async def test_a_job_dropped_on_two_boards_has_a_row_for_each_posting(engine: AsyncEngine) -> None:
    person = await add_person(engine, "sales")
    twins = [
        await add_posting(engine, "Sales Engineer", source=source) for source in ("ashby", "lever")
    ]

    assert await select(engine, person) == []
    assert await dropped(engine, person) == dict.fromkeys(twins, ("word", "sales"))


async def test_the_chosen_postings_carry_what_the_model_is_sent(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    posting = await add_posting(engine, "Backend Engineer")

    async with make_sessionmaker(engine)() as session, session.begin():
        (chosen,) = await select_batch(session, person, PROFILE, 25)

    assert (chosen.id, chosen.title, chosen.company, chosen.location) == (
        posting,
        "Backend Engineer",
        "Example Co",
        "Remote",
    )
    assert chosen.content_html == "<p>About Backend Engineer</p>"


async def test_each_selection_makes_the_record_match_the_rules_as_they_stand(
    engine: AsyncEngine,
) -> None:
    person, other = await add_person(engine, "sales", "lead"), await add_person(engine, "sales")
    sales = await add_posting(engine, "Sales Engineer", day=2)
    lead = await add_posting(engine, "Sales Lead", day=1)
    await select(engine, person)
    await select(engine, other)
    first_dropped = await run(
        engine,
        "SELECT dropped_at FROM dropped_postings WHERE person_id = :person AND posting_id = :lead",
        person=person,
        lead=lead,
    )

    await set_words(engine, person, "lead")

    assert await select(engine, person) == [sales]
    assert await dropped(engine, person) == {lead: ("word", "lead")}
    # It has been out since the first time, whatever the reason now.
    assert first_dropped == await run(
        engine, "SELECT dropped_at FROM dropped_postings WHERE person_id = :person", person=person
    )
    assert len(await dropped(engine, other)) == 2  # another person's record is theirs


async def test_a_change_to_the_profile_lets_a_posting_back(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    intern = await add_posting(engine, "Engineering Intern")
    assert await select(engine, person) == []

    wanted = Profile(target_titles=["Engineering Intern"])

    assert await select(engine, person, profile=wanted) == [intern]
    assert await dropped(engine, person) == {}


async def test_a_scored_posting_is_never_dropped_after_the_fact(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    posting = await add_posting(engine, "Sales Engineer")
    await run(
        engine,
        "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
        "VALUES (:person, :posting, 'scored', 4, 'A close match.', 'a-model')",
        person=person,
        posting=posting,
    )

    await set_words(engine, person, "sales")

    assert await select(engine, person) == []
    assert await dropped(engine, person) == {}


async def test_a_closed_posting_leaves_the_record(engine: AsyncEngine) -> None:
    person = await add_person(engine, "sales")
    posting = await add_posting(engine, "Sales Engineer")
    await select(engine, person)
    assert posting in await dropped(engine, person)

    await run(engine, "UPDATE postings SET closed_at = now()")
    await select(engine, person)

    assert await dropped(engine, person) == {}


async def test_more_drops_than_one_statement_can_carry_are_all_recorded(
    engine: AsyncEngine,
) -> None:
    # PostgreSQL takes at most 65,535 parameters in one statement.
    many = 17_000
    person = await add_person(engine, "sales")
    await run(
        engine,
        "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
        "first_seen_at, last_seen_at) SELECT 'greenhouse', 'example', number::text, "
        "'Sales Engineer', 'https://boards.example.com/1', now(), now(), now() "
        "FROM generate_series(1, :many) AS number",
        many=many,
    )

    assert await select(engine, person) == []
    assert len(await dropped(engine, person)) == many
    await set_words(engine, person)
    assert len(await select(engine, person)) == 25
    assert await dropped(engine, person) == {}
