"""One job listed on several boards: rated once for a person, and shown once.

Each test starts from empty tables in this module's own database, since both
questions read every open posting. Every posting is the same job unless the
test says otherwise.
"""

import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from job_board.database import make_sessionmaker
from job_board.leads import leads_statement
from job_board.scoring.people import unscored_postings

START = datetime(2026, 9, 1, tzinfo=UTC)
# In the fixed order the module gives two boards: by source, then by board, with
# Jobicy, which lists other employers' jobs, after every employer's own.
FIRST = ("ashby", "ottermere")
SECOND = ("greenhouse", "ottermere")
THIRD = ("lever", "ottermere")
LAST = ("jobicy", "jobicy")


class Jobs:
    """The postings, people and scores of one test."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def _run(self, sql: str, **values: object) -> int:
        async with self.engine.begin() as connection:
            found: int = (await connection.execute(text(sql), values)).scalar_one()
        return found

    async def person(self) -> int:
        return await self._run(
            "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id",
            user=f"user_{secrets.token_hex(12)}",
        )

    async def posting(
        self,
        on: tuple[str, str],
        *,
        title: str = "Data Engineer",
        company: str | None = None,
        location: str | None = "Lisbon",
        published: datetime = START,
        seen: datetime = START,
    ) -> int:
        source, board = on
        return await self._run(
            "INSERT INTO postings (source, board, external_id, title, company_name, location, "
            "url, first_published_at, first_seen_at, last_seen_at) VALUES (:source, :board, "
            ":external, :title, :company, :location, 'https://jobs.example.com/1', :published, "
            ":seen, :seen) RETURNING id",
            source=source,
            board=board,
            external=secrets.token_hex(8),
            title=title,
            company=company,
            location=location,
            published=published,
            seen=seen,
        )

    async def close(self, posting: int, at: datetime = START + timedelta(days=9)) -> None:
        await self._run(
            "UPDATE postings SET closed_at = :at WHERE id = :id RETURNING id", at=at, id=posting
        )

    async def rate(self, person: int, posting: int, score: int | None = 3) -> None:
        """A rating, or with no score an answer that could not be read."""
        await self._run(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) VALUES "
            "(:person, :posting, :outcome, :score, :reason, 'a-model') RETURNING id",
            person=person,
            posting=posting,
            outcome="unreadable" if score is None else "scored",
            score=score,
            reason=None if score is None else "A fair match.",
        )

    async def to_rate(self, person: int) -> list[int]:
        async with make_sessionmaker(self.engine)() as session:
            return [row.id for row in await unscored_postings(session, person, 25)]

    async def leads(self, person: int) -> list[tuple[int, int]]:
        """Each lead's posting and score, best first."""
        async with self.engine.connect() as connection:
            rows = (await connection.execute(leads_statement(person))).all()
        assert all(row.total == len(rows) for row in rows), "the total counts what is shown"
        return [(row.posting_id, row.score) for row in rows]


@pytest.fixture
async def jobs(module_database_url: str) -> AsyncIterator[Jobs]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE people, postings RESTART IDENTITY CASCADE"))
    yield Jobs(engine)
    await engine.dispose()


async def test_one_job_on_three_boards_is_rated_once_and_shown_once(jobs: Jobs) -> None:
    person = await jobs.person()
    # Planted last first, so neither the id nor the date picks the first board.
    await jobs.posting(THIRD, published=START + timedelta(days=2))
    await jobs.posting(SECOND, published=START + timedelta(days=1))
    first = await jobs.posting(FIRST)

    assert await jobs.to_rate(person) == [first]
    await jobs.rate(person, first, 4)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(first, 4)]


async def test_the_employers_own_posting_is_rated_and_shown_before_jobicys(jobs: Jobs) -> None:
    person = await jobs.person()
    named = "Ottermere Analytics"
    # Lever sorts after Jobicy by name, so the name alone would pick Jobicy's.
    ours = await jobs.posting(LAST, company=named, published=START + timedelta(days=1))
    employers = await jobs.posting(THIRD, company=named)

    assert await jobs.to_rate(person) == [employers]
    await jobs.rate(person, employers, 4)
    await jobs.rate(person, ours, 5)

    assert await jobs.leads(person) == [(employers, 4)]


async def test_an_open_twin_reads_the_employers_rating_before_jobicys(jobs: Jobs) -> None:
    person = await jobs.person()
    ratings = {THIRD: 4, LAST: 5}
    rated = {on: await jobs.posting(on, company="Ottermere") for on in ratings}
    for on, score in ratings.items():
        await jobs.rate(person, rated[on], score)
    unrated = await jobs.posting(SECOND, company="Ottermere")

    await jobs.close(rated[THIRD])
    await jobs.close(rated[LAST])

    assert await jobs.leads(person) == [(unrated, ratings[THIRD])]


async def test_the_board_a_rating_is_on_is_shown_whichever_comes_first(jobs: Jobs) -> None:
    person = await jobs.person()
    second = await jobs.posting(SECOND)
    await jobs.rate(person, second, 5)
    await jobs.posting(FIRST)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(second, 5)]


async def test_of_two_postings_already_rated_the_first_board_is_shown_with_its_own_rating(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    await jobs.rate(person, await jobs.posting(SECOND), 5)
    first = await jobs.posting(FIRST)
    await jobs.rate(person, first, 2)

    assert await jobs.leads(person) == [(first, 2)]


async def test_a_lead_outlives_the_rated_posting_and_is_not_rated_again(jobs: Jobs) -> None:
    person = await jobs.person()
    first, second, third = [await jobs.posting(on) for on in (FIRST, SECOND, THIRD)]
    await jobs.rate(person, first, 4)

    await jobs.close(first)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(second, 4)]

    await jobs.close(second)
    assert await jobs.leads(person) == [(third, 4)]

    await jobs.close(third)
    assert await jobs.leads(person) == []


async def test_an_unrated_posting_that_closes_leaves_its_twin_to_be_rated(jobs: Jobs) -> None:
    person = await jobs.person()
    first, second = await jobs.posting(FIRST), await jobs.posting(SECOND)

    await jobs.close(first)

    assert await jobs.to_rate(person) == [second]


async def test_two_openings_on_one_board_are_both_rated_and_both_shown(jobs: Jobs) -> None:
    person = await jobs.person()
    one, other = await jobs.posting(FIRST), await jobs.posting(FIRST)
    assert sorted(await jobs.to_rate(person)) == [one, other]
    await jobs.rate(person, one, 4)

    assert await jobs.to_rate(person) == [other]
    await jobs.rate(person, other, 3)

    assert await jobs.leads(person) == [(one, 4), (other, 3)]


@pytest.mark.parametrize("elsewhere", [FIRST, THIRD])
async def test_two_openings_on_one_board_stay_two_beside_a_twin_elsewhere(
    jobs: Jobs, elsewhere: tuple[str, str]
) -> None:
    person = await jobs.person()
    one = await jobs.posting(SECOND)
    await jobs.rate(person, one, 4)
    await jobs.posting(elsewhere)
    # The twin elsewhere is covered by the first opening's rating, so a wait
    # for it to be rated would never end.
    other = await jobs.posting(SECOND)

    assert await jobs.to_rate(person) == [other]
    await jobs.rate(person, other, 3)

    assert await jobs.leads(person) == [(one, 4), (other, 3)]


async def test_openings_that_read_one_rating_elsewhere_all_show_once_it_closes(jobs: Jobs) -> None:
    person = await jobs.person()
    rated = await jobs.posting(FIRST)
    await jobs.rate(person, rated, 4)
    one, other = await jobs.posting(SECOND), await jobs.posting(SECOND)
    assert await jobs.leads(person) == [(rated, 4)]

    await jobs.close(rated)

    assert await jobs.to_rate(person) == []
    assert sorted(await jobs.leads(person)) == [(one, 4), (other, 4)]


async def test_an_opening_posted_again_on_its_board_hides_no_lead_while_it_waits(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    before = await jobs.posting(FIRST)
    await jobs.rate(person, before, 4)
    second = await jobs.posting(SECOND)
    await jobs.close(before)
    again = await jobs.posting(FIRST)

    # A new opening is not its board's old one, so it is still to be rated.
    assert await jobs.to_rate(person) == [again]
    assert await jobs.leads(person) == [(second, 4)]

    await jobs.rate(person, again, 2)
    assert await jobs.leads(person) == [(again, 2)]


async def test_a_posting_closed_before_another_was_seen_is_not_its_twin(jobs: Jobs) -> None:
    person = await jobs.person()
    last_year = await jobs.posting(FIRST)
    await jobs.rate(person, last_year, 5)
    await jobs.close(last_year, at=START + timedelta(days=9))

    this_year = await jobs.posting(SECOND, seen=START + timedelta(days=300))

    assert await jobs.leads(person) == []
    assert await jobs.to_rate(person) == [this_year]


async def test_an_answer_nobody_could_read_is_not_paid_for_again_on_a_twin(jobs: Jobs) -> None:
    person = await jobs.person()
    await jobs.rate(person, await jobs.posting(FIRST), None)
    await jobs.posting(SECOND)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == []


async def test_one_persons_rating_neither_spares_nor_shows_anothers(jobs: Jobs) -> None:
    rated, unrated = await jobs.person(), await jobs.person()
    first = await jobs.posting(FIRST)
    second = await jobs.posting(SECOND)
    await jobs.rate(rated, second, 5)

    assert await jobs.to_rate(unrated) == [first]
    assert await jobs.leads(unrated) == []


async def test_other_jobs_are_left_alone(jobs: Jobs) -> None:
    person = await jobs.person()
    postings = [
        await jobs.posting(FIRST),
        await jobs.posting(SECOND, title="Senior Data Engineer"),
        await jobs.posting(THIRD, location="Porto"),
        await jobs.posting(SECOND, company="Quillfeather"),
    ]
    assert sorted(await jobs.to_rate(person)) == postings
    for posting in postings:
        await jobs.rate(person, posting, 3)

    assert sorted(await jobs.leads(person)) == [(posting, 3) for posting in postings]
