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
from job_board.profiles.profile import Profile, stored_profile
from job_board.scoring.selection import select_batch

START = datetime(2026, 9, 1, 12, tzinfo=UTC)
PROFILE = Profile(target_titles=["Staff Engineer"])


@pytest.fixture
async def engine(module_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(
            text("TRUNCATE people, postings, settings_boards RESTART IDENTITY CASCADE")
        )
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
    engine: AsyncEngine,
    title: str,
    day: int = 0,
    source: str = "greenhouse",
    *,
    board: str = "example",
    company: str | None = "Example Co",
    place: str = "Remote",
    workplace: str | None = None,
    named: bool = True,
) -> int:
    """An open posting, published this many days after the start.

    ``named`` says whether the settings name its board.
    """
    rows = await run(
        engine,
        "WITH named AS (INSERT INTO settings_boards (source, board) "
        "SELECT :source, :board WHERE :named ON CONFLICT DO NOTHING) "
        "INSERT INTO postings (source, board, external_id, title, company_name, location, url, "
        "workplace, pay_summary, content_html, first_published_at, source_updated_at, "
        "first_seen_at, last_seen_at) VALUES (:source, :board, :external, :title, "
        ":company, :place, 'https://boards.example.com/1', :workplace, '$150,000 a year', "
        ":content, :published, now(), now(), now()) RETURNING id",
        source=source,
        board=board,
        named=named,
        company=company,
        external=str(secrets.randbelow(10**12)),
        title=title,
        place=place,
        workplace=workplace,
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
        selection = await select_batch(session, person, profile, limit)
    return [posting.id for posting in selection.postings]


async def dropped(engine: AsyncEngine, person: int) -> dict[int, tuple[str, str]]:
    rows = await run(
        engine,
        "SELECT posting_id, kind, word FROM dropped_postings WHERE person_id = :person",
        person=person,
    )
    return {row.posting_id: (row.kind, row.word) for row in rows}


async def rate(engine: AsyncEngine, person: int, posting: int) -> None:
    await run(
        engine,
        "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
        "VALUES (:person, :posting, 'scored', 3, 'A fair match.', 'a-model')",
        person=person,
        posting=posting,
    )


async def paste(engine: AsyncEngine, person: int, posting: int, *, removed: bool = False) -> None:
    """A link of this person's to a posting already in the table."""
    await run(
        engine,
        "INSERT INTO pasted_links (person_id, source, board, external_id, removed_at) "
        "SELECT :person, source, board, external_id, CASE WHEN :removed THEN now() END "
        "FROM postings WHERE id = :posting",
        person=person,
        posting=posting,
        removed=removed,
    )


async def test_a_dropped_posting_gives_its_place_to_the_next_one(engine: AsyncEngine) -> None:
    person = await add_person(engine, "sales")
    oldest = await add_posting(engine, "Platform Engineer", day=0)
    middle = await add_posting(engine, "Staff Engineer, Sales", day=1)
    sales = await add_posting(engine, "Sales Software Engineer", day=2)
    newest = await add_posting(engine, "Backend Engineer", day=3)
    # Past the batch's end, and still recorded: every open posting is judged.
    intern = await add_posting(engine, "Software Engineer Intern", day=-1)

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
    first = await add_posting(engine, "Software Engineer Sales", source="ashby")
    second = await add_posting(engine, "Software Engineer, Sales", source="greenhouse")
    await add_posting(engine, "Software Engineer, Sales", source="lever")

    assert await select(engine, person) == [second]
    assert await dropped(engine, person) == {first: ("word", "sales")}


async def test_a_job_dropped_on_two_boards_has_a_row_for_each_posting(engine: AsyncEngine) -> None:
    person = await add_person(engine, "sales")
    twins = [
        await add_posting(engine, "Sales Software Engineer", source=source)
        for source in ("ashby", "lever")
    ]

    assert await select(engine, person) == []
    assert await dropped(engine, person) == dict.fromkeys(twins, ("word", "sales"))


async def test_two_boards_postings_of_one_job_take_one_place_in_the_batch(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    first = await add_posting(engine, "Staff Engineer, Search", 3)
    second = await add_posting(engine, "Staff Engineer, Search", 2, "lever")
    other = await add_posting(engine, "Staff Engineer, Maps", 1)

    batch = await select(engine, person, limit=2)
    assert len(batch) == 2 and other in batch and (first in batch) != (second in batch)


async def test_the_chosen_postings_carry_what_the_model_is_sent(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    posting = await add_posting(engine, "Backend Engineer", workplace="remote")

    async with make_sessionmaker(engine)() as session, session.begin():
        (chosen,) = (await select_batch(session, person, PROFILE, 25)).postings

    assert (chosen.id, chosen.title, chosen.company, chosen.location) == (
        posting,
        "Backend Engineer",
        "Example Co",
        "Remote",
    )
    assert (chosen.workplace, chosen.pay_summary, chosen.content_html) == (
        "remote",
        "$150,000 a year",
        "<p>About Backend Engineer</p>",
    )


async def test_the_search_reads_where_the_source_says_the_work_is_done(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    places = {
        "remote_ok": True,
        "offices": [],
        "states": ["MA"],
        "will_relocate": False,
        "relocate_for": [],
    }
    profile = stored_profile({"target_titles": ["Staff Engineer"], "places": places})
    marked = await add_posting(engine, "Backend Engineer", place="Austin, TX", workplace="remote")
    await add_posting(engine, "Backend Engineer", place="Austin, TX", workplace="hybrid")

    assert await select(engine, person, profile=profile) == [marked]


async def test_a_job_whose_first_board_is_outside_the_search_is_rated_by_its_second(
    engine: AsyncEngine,
) -> None:
    # One job at one place, which only the second board marks as remote.
    person = await add_person(engine)
    places = {
        "remote_ok": True,
        "offices": [],
        "states": ["MA"],
        "will_relocate": False,
        "relocate_for": [],
    }
    profile = stored_profile({"target_titles": ["Staff Engineer"], "places": places})
    await add_posting(engine, "Backend Engineer", source="ashby", place="Austin, TX")
    second, _third = [
        await add_posting(
            engine, "Backend Engineer", source=source, place="Austin, TX", workplace="remote"
        )
        for source in ("greenhouse", "lever")
    ]

    assert await select(engine, person, profile=profile) == [second]
    assert await dropped(engine, person) == {}


async def test_the_boards_name_stands_for_a_company_they_would_move_for(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    places = {
        "remote_ok": False,
        "offices": [{"city": "New York", "days_a_week": 3}],
        "states": [],
        "will_relocate": False,
        "relocate_for": ["Acme Robotics"],
    }
    profile = stored_profile({"target_titles": ["Staff Engineer"], "places": places})
    moved_for = await add_posting(
        engine, "Backend Engineer", board="acmerobotics", company=None, place="Austin, TX"
    )
    await add_posting(engine, "Backend Engineer", board="other", company=None, place="Austin, TX")

    assert await select(engine, person, profile=profile) == [moved_for]


async def test_each_selection_makes_the_record_match_the_rules_as_they_stand(
    engine: AsyncEngine,
) -> None:
    person, other = await add_person(engine, "sales", "lead"), await add_person(engine, "sales")
    sales = await add_posting(engine, "Sales Software Engineer", day=2)
    lead = await add_posting(engine, "Lead Sales Software Engineer", day=1)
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
    posting = await add_posting(engine, "Sales Software Engineer")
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
    posting = await add_posting(engine, "Sales Software Engineer")
    await select(engine, person)
    assert posting in await dropped(engine, person)

    await run(engine, "UPDATE postings SET closed_at = now()")
    await select(engine, person)

    assert await dropped(engine, person) == {}


async def test_a_pasted_posting_comes_first_whatever_its_title_says(engine: AsyncEngine) -> None:
    person = await add_person(engine, "sales")
    newest = await add_posting(engine, "Platform Engineer", day=3)
    sales = await add_posting(engine, "Junior Ruby Sales Software Engineer", day=0)
    kept = await add_posting(engine, "Backend Engineer", day=1)
    assert await select(engine, person) == [newest, kept]
    assert sales in await dropped(engine, person)

    await paste(engine, person, sales)
    await paste(engine, person, kept)

    assert await select(engine, person) == [kept, sales, newest]
    assert await dropped(engine, person) == {}
    # It takes a place in the batch like any other.
    assert await select(engine, person, limit=2) == [kept, sales]


async def test_a_pasted_posting_is_rated_in_place_of_its_copy_on_an_earlier_board(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    earlier = await add_posting(engine, "Backend Engineer", source="ashby", day=1)
    pasted = await add_posting(engine, "Backend Engineer", source="greenhouse")
    assert await select(engine, person) == [earlier]

    await paste(engine, person, pasted)

    assert await select(engine, person) == [pasted]


async def test_a_pasted_posting_is_rated_though_a_word_drops_its_copy_on_an_earlier_board(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine, "sales")
    copies = [
        await add_posting(engine, "Sales Software Engineer", source=source)
        for source in ("ashby", "greenhouse", "lever")
    ]
    assert await select(engine, person) == []
    assert set(await dropped(engine, person)) == set(copies)

    await paste(engine, person, copies[1])

    assert await select(engine, person) == [copies[1]]
    # The job is being rated, so no copy of it is listed as filtered out.
    assert await dropped(engine, person) == {}


async def test_a_posting_pasted_on_two_boards_at_once_is_rated_on_one(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    later = await add_posting(engine, "Backend Engineer", source="lever", day=1)
    first = await add_posting(engine, "Backend Engineer", source="greenhouse")
    for posting in (later, first):
        await paste(engine, person, posting)

    assert await select(engine, person) == [first]


async def test_a_pasted_posting_its_board_stopped_showing_is_still_rated(
    engine: AsyncEngine,
) -> None:
    # Old beside its copy, so the choice of a board would pass it over.
    person = await add_person(engine)
    old = await add_posting(engine, "Backend Engineer", source="ashby")
    await add_posting(engine, "Backend Engineer", source="lever")
    await run(
        engine,
        "UPDATE postings SET last_seen_at = now() - interval '9 days' WHERE id = :id",
        id=old,
    )
    await paste(engine, person, old)

    assert await select(engine, person) == [old]


async def test_a_pasted_posting_reads_the_rating_its_copy_has(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    rated = await add_posting(engine, "Backend Engineer", source="ashby")
    await paste(engine, person, await add_posting(engine, "Backend Engineer", source="lever"))
    await run(
        engine,
        "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
        "VALUES (:person, :posting, 'scored', 3, 'A fair match.', 'a-model')",
        person=person,
        posting=rated,
    )

    assert await select(engine, person) == []


async def test_a_pasted_posting_must_still_be_open_and_unscored(engine: AsyncEngine) -> None:
    person = await add_person(engine)
    scored = await add_posting(engine, "Junior Engineer", day=1)
    closed = await add_posting(engine, "Junior Designer", day=2)
    for posting in (scored, closed):
        await paste(engine, person, posting)
    await run(engine, "UPDATE postings SET closed_at = now() WHERE id = :id", id=closed)
    await run(
        engine,
        "INSERT INTO scores (person_id, posting_id, outcome, model) "
        "VALUES (:person, :posting, 'unreadable', 'a-model')",
        person=person,
        posting=scored,
    )

    assert await select(engine, person) == []


async def test_only_a_live_link_of_the_person_s_own_puts_a_posting_first(
    engine: AsyncEngine,
) -> None:
    person, other = await add_person(engine, "sales"), await add_person(engine)
    sales = await add_posting(engine, "Sales Software Engineer", day=0)
    newest = await add_posting(engine, "Platform Engineer", day=1)
    await paste(engine, other, sales)
    await paste(engine, person, sales, removed=True)

    assert await select(engine, person) == [newest]
    assert await dropped(engine, person) == {sales: ("word", "sales")}
    assert await select(engine, other) == [sales, newest]


@pytest.mark.parametrize(
    ("title", "place"),
    [("Pastry Chef", "Remote"), ("Platform Engineer", "Austin, TX")],
    ids=["by title", "by place"],
)
async def test_a_pasted_posting_outside_the_search_is_rated_and_not_counted(
    engine: AsyncEngine, title: str, place: str
) -> None:
    person = await add_person(engine)
    places = {
        "remote_ok": True,
        "offices": [],
        "states": ["MA"],
        "will_relocate": False,
        "relocate_for": [],
    }
    profile = stored_profile({"target_titles": ["Staff Engineer"], "places": places})
    pasted = await add_posting(engine, title, place=place)
    inside = await add_posting(engine, "Backend Engineer", day=1)

    async def selected() -> tuple[list[int], int]:
        async with make_sessionmaker(engine)() as session, session.begin():
            selection = await select_batch(session, person, profile, 25)
        return [posting.id for posting in selection.postings], selection.outside.total()

    assert await selected() == ([inside], 1)

    await paste(engine, person, pasted)

    assert await selected() == ([pasted, inside], 0)
    assert await dropped(engine, person) == {}


async def test_a_copy_on_a_board_only_someone_else_linked_is_not_rated_and_hides_nothing(
    engine: AsyncEngine,
) -> None:
    linker, other = await add_person(engine), await add_person(engine)
    # The linked board comes first in the fixed order, so its copy would be the one rated.
    linked = await add_posting(engine, "Staff Engineer", source="ashby", named=False)
    real = await add_posting(engine, "Staff Engineer", source="greenhouse")
    # Nothing links this very posting: the link is to the board's other one.
    beside = await add_posting(engine, "Backend Engineer", day=1, source="ashby", named=False)
    await paste(engine, linker, linked)

    assert await select(engine, other) == [real]
    assert await select(engine, linker) == [linked, beside]


async def test_a_flood_on_someone_elses_linked_board_changes_nobodys_batches(
    engine: AsyncEngine,
) -> None:
    linker, other = await add_person(engine), await add_person(engine, "sales")
    real = [
        await add_posting(engine, "Staff Engineer", day=n, company=f"Example {n}")
        for n in range(30)
    ]
    # Newer than every other, and one a word of the other person's would drop.
    flood = [
        await add_posting(
            engine, title, day=90, source="lever", board="flood", company=f"Flood {n}", named=False
        )
        for n, title in enumerate(["Software Engineer, Sales"] + ["Backend Engineer"] * 119)
    ]
    await paste(engine, linker, flood[-1])

    first = await select(engine, other)
    for posting in first:
        await rate(engine, other, posting)
    second = await select(engine, other)

    assert [*first, *second] == real[::-1]
    assert await dropped(engine, other) == {}
    assert set(await select(engine, linker)) <= set(flood)


async def test_a_linked_board_that_the_settings_name_reaches_everybody(engine: AsyncEngine) -> None:
    linker, other = await add_person(engine), await add_person(engine)
    posting = await add_posting(engine, "Staff Engineer")
    await paste(engine, linker, posting)

    assert await select(engine, other) == [posting]
    assert await select(engine, linker) == [posting]


async def test_two_people_who_linked_one_board_each_keep_it_by_their_own_link(
    engine: AsyncEngine,
) -> None:
    stays, leaves = await add_person(engine), await add_person(engine)
    posting = await add_posting(engine, "Staff Engineer", named=False)
    await paste(engine, stays, posting)
    await paste(engine, leaves, posting, removed=True)

    assert await select(engine, stays) == [posting]
    assert await select(engine, leaves) == []


async def test_a_rating_of_a_copy_someone_else_linked_does_not_stand_for_the_real_job(
    engine: AsyncEngine,
) -> None:
    linker, other = await add_person(engine), await add_person(engine)
    linked = await add_posting(engine, "Staff Engineer", source="ashby", named=False)
    real = await add_posting(engine, "Staff Engineer", source="greenhouse")
    await paste(engine, linker, linked)
    for person in (linker, other):
        await rate(engine, person, linked)

    assert await select(engine, other) == [real]
    assert await select(engine, linker) == []


async def test_a_job_rated_by_a_link_taken_back_since_is_not_paid_for_again(
    engine: AsyncEngine,
) -> None:
    person = await add_person(engine)
    linked = await add_posting(engine, "Staff Engineer", source="ashby", named=False)
    await paste(engine, person, linked, removed=True)
    await rate(engine, person, linked)
    await add_posting(engine, "Staff Engineer", source="greenhouse")

    assert await select(engine, person) == []


async def test_more_drops_than_one_statement_can_carry_are_all_recorded(
    engine: AsyncEngine,
) -> None:
    # PostgreSQL takes at most 65,535 parameters in one statement.
    many = 17_000
    person = await add_person(engine, "sales")
    await run(
        engine,
        "WITH named AS (INSERT INTO settings_boards VALUES ('greenhouse', 'example')) "
        "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
        "first_seen_at, last_seen_at) SELECT 'greenhouse', 'example', number::text, "
        "'Sales Software Engineer', 'https://boards.example.com/1', now(), now(), now() "
        "FROM generate_series(1, :many) AS number",
        many=many,
    )
    # With statistics from before these rows, PostgreSQL can expect next to no open
    # posting and go through every pair of the job's, which takes minutes.
    await run(engine, "ANALYZE postings")

    assert await select(engine, person) == []
    assert len(await dropped(engine, person)) == many
    await set_words(engine, person)
    assert len(await select(engine, person)) == 25
    assert await dropped(engine, person) == {}
