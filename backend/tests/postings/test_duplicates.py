"""One job listed on several boards: rated once for a person, and shown once.

Each test starts from empty tables in this module's own database, since both
questions read every open posting. Every posting is the same job unless the
test says otherwise.
"""

import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

import pytest
from sqlalchemy import exists, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import aliased

from job_board.database import make_sessionmaker
from job_board.leads.listing import leads_statement
from job_board.leads.rank import lead_rank
from job_board.leads.search_request import LeadSearch
from job_board.leads.weights import DEFAULT_WEIGHTS
from job_board.models import Posting
from job_board.postings.duplicates import (
    SLACK,
    asked_for_first,
    one_board_each,
    rating_read,
    shown_among,
    still_to_be_rated,
    twins,
)
from job_board.profiles.profile import Profile
from job_board.scoring.selection import select_batch

START = datetime(2026, 9, 1, tzinfo=UTC)
# In the fixed order the module gives two boards: by source, then by board, with
# Jobicy, which lists other employers' jobs, after every employer's own.
FIRST = ("ashby", "ottermere")
SECOND = ("greenhouse", "ottermere")
THIRD = ("lever", "ottermere")
LAST = ("jobicy", "jobicy")
A_MOMENT = timedelta(microseconds=1)


class Listed(NamedTuple):
    """A posting as ``one_board_each`` asks for it."""

    posting_id: int
    job_key: str
    source: str
    board: str
    fresh: bool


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
        last_seen: datetime | None = None,
        named: bool = True,
    ) -> int:
        """A posting first seen at ``seen``, and last seen then too unless said otherwise.

        ``named`` says whether the settings name its board.
        """
        source, board = on
        return await self._run(
            "WITH named AS (INSERT INTO settings_boards (source, board) "
            "SELECT :source, :board WHERE :named ON CONFLICT DO NOTHING) "
            "INSERT INTO postings (source, board, external_id, title, company_name, location, "
            "url, first_published_at, first_seen_at, last_seen_at) VALUES (:source, :board, "
            ":external, :title, :company, :location, 'https://jobs.example.com/1', :published, "
            ":seen, :last_seen) RETURNING id",
            source=source,
            board=board,
            named=named,
            external=secrets.token_hex(8),
            title=title,
            company=company,
            location=location,
            published=published,
            seen=seen,
            last_seen=seen if last_seen is None else last_seen,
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

    async def mark(self, person: int, posting: int, kind: str = "passed") -> None:
        await self._run(
            "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
            "VALUES (:person, :posting, :kind, '{}') RETURNING id",
            person=person,
            posting=posting,
            kind=kind,
        )

    async def to_rate(self, person: int) -> list[int]:
        """The next batch of someone whose search and checks let every one of these titles by."""
        numbers = ["One", "Two", "Three", "Four", "Five", "Six", "Seven"]
        anyone = Profile(target_titles=["Data Engineer", "Writer", *numbers])
        async with make_sessionmaker(self.engine)() as session:
            batch = await select_batch(session, person, anyone, 25)
        return [chosen.id for chosen in batch.postings]

    async def still_to_rate(self, person: int) -> list[Listed]:
        """The postings left for this person before one board is picked for each job."""
        async with self.engine.connect() as connection:
            rows = await connection.execute(select(still_to_be_rated(person)))
        return [Listed(**row) for row in rows.mappings()]

    async def shown(self, person: int, postings: list[int]) -> list[int]:
        """Of these postings, those a list of postings nobody rated shows this person."""
        given = select(Posting.id).where(Posting.id.in_(postings))
        async with self.engine.connect() as connection:
            return list(await connection.scalars(select(shown_among(given, person).c.posting_id)))

    async def are_twins(self, one: int, other: int) -> bool:
        """Whether two postings are one job on two boards, whichever is asked about first."""
        this, that = aliased(Posting), aliased(Posting)
        answers = (
            select(twins(this, that), twins(that, this))
            .join(that, that.id == other)
            .where(this.id == one)
        )
        async with self.engine.connect() as connection:
            [(there, back)] = (await connection.execute(answers)).all()
        assert there == back
        return bool(there)

    async def reads_a_rating(self, person: int, posting: int) -> bool:
        """Whether a posting has a rating of the person's to read, its own or a twin's."""
        read = select(rating_read(Posting, person)).where(Posting.id == posting)
        async with self.engine.connect() as connection:
            return await connection.scalar(read) is not None

    async def leads(self, person: int) -> list[tuple[int, int]]:
        """Each lead's posting and score, best first."""
        rank = lead_rank(DEFAULT_WEIGHTS, pay=None, places=None, now=START)
        async with self.engine.connect() as connection:
            statement = leads_statement(
                person, rank, LeadSearch(), places=None, companies=None, now=START
            )
            rows = (await connection.execute(statement)).all()
        assert all(row.total == len(rows) for row in rows), "the total counts what is shown"
        return [(row.posting_id, row.score) for row in rows]


@pytest.fixture
async def jobs(module_database_url: str) -> AsyncIterator[Jobs]:
    engine = create_async_engine(module_database_url)
    async with engine.begin() as connection:
        await connection.execute(
            text("TRUNCATE people, postings, settings_boards RESTART IDENTITY CASCADE")
        )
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


async def test_a_job_that_moves_boards_between_two_runs_is_not_rated_again(jobs: Jobs) -> None:
    person = await jobs.person()
    before = await jobs.posting(FIRST)
    await jobs.rate(person, before, 4)
    closed = START + timedelta(days=9)
    await jobs.close(before, at=closed)

    after = await jobs.posting(SECOND, seen=closed + timedelta(days=2))

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(after, 4)]


async def test_a_job_that_comes_back_past_two_days_later_is_another_opening(jobs: Jobs) -> None:
    person = await jobs.person()
    before = await jobs.posting(FIRST)
    await jobs.rate(person, before, 4)
    closed = START + timedelta(days=9)
    await jobs.close(before, at=closed)

    after = await jobs.posting(SECOND, seen=closed + timedelta(days=2) + A_MOMENT)

    assert await jobs.to_rate(person) == [after]
    assert await jobs.leads(person) == []


CLOSED = START + timedelta(days=9)


@pytest.mark.parametrize(
    ("rated_on", "closed", "open_on", "seen", "one_job"),
    [
        (SECOND, CLOSED, FIRST, START, True),
        (SECOND, CLOSED, FIRST, START - timedelta(days=90), True),
        (SECOND, CLOSED, FIRST, CLOSED + SLACK, True),
        (SECOND, CLOSED, FIRST, CLOSED + SLACK + A_MOMENT, False),
        (SECOND, CLOSED, ("greenhouse", "harbour"), START, True),
        (SECOND, CLOSED, ("lever", "ottermere"), START, True),
        (SECOND, CLOSED, SECOND, START, False),
        (SECOND, None, FIRST, START + timedelta(days=90), True),
        (SECOND, None, FIRST, START - timedelta(days=90), True),
        (SECOND, None, SECOND, START, False),
    ],
    ids=[
        "seen while the rated one was open",
        "seen long before the rated one",
        "seen two days after the rated one closed",
        "seen a moment past that",
        "another board of the same source",
        "a board of the same name on another source",
        "the same board",
        "both open, the rated one far older",
        "both open, the rated one far newer",
        "both open on one board",
    ],
)
async def test_one_rule_says_what_is_rated_what_is_shown_and_whose_rating_is_read(
    jobs: Jobs,
    rated_on: tuple[str, str],
    closed: datetime | None,
    open_on: tuple[str, str],
    seen: datetime,
    one_job: bool,
) -> None:
    person = await jobs.person()
    # Stale beside the other when it is open, so the lead is the other where that reads a rating.
    long_ago = START - timedelta(days=100)
    rated = await jobs.posting(rated_on, company="Ottermere", last_seen=long_ago)
    await jobs.rate(person, rated, 4)
    if closed is not None:
        await jobs.close(rated, at=closed)
    unrated = await jobs.posting(open_on, company="Ottermere", seen=seen)

    assert await jobs.are_twins(unrated, rated) is one_job
    assert await jobs.reads_a_rating(person, unrated) is one_job
    left = [row.posting_id for row in await jobs.still_to_rate(person)]
    assert left == ([] if one_job else [unrated])
    shown = [unrated] if one_job else [] if closed else [rated]
    assert await jobs.leads(person) == [(posting, 4) for posting in shown]


async def test_an_answer_nobody_could_read_leaves_a_twin_to_be_rated(jobs: Jobs) -> None:
    person = await jobs.person()
    first, second = await jobs.posting(FIRST), await jobs.posting(SECOND)
    await jobs.rate(person, first, None)

    assert await jobs.to_rate(person) == [second]
    await jobs.rate(person, second, 4)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(second, 4)]


async def test_a_board_nobody_reads_any_more_holds_back_no_live_copy(jobs: Jobs) -> None:
    person = await jobs.person()
    await jobs.posting(FIRST)
    live = await jobs.posting(SECOND, last_seen=START + timedelta(days=30))

    assert await jobs.to_rate(person) == [live]
    await jobs.rate(person, live, 4)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(live, 4)]


async def test_a_board_nobody_reads_any_more_hides_no_live_copy(jobs: Jobs) -> None:
    person = await jobs.person()
    stale = await jobs.posting(FIRST)
    await jobs.rate(person, stale, 4)
    live = await jobs.posting(SECOND, last_seen=START + timedelta(days=30))

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(live, 4)]


async def test_a_posting_last_seen_long_ago_is_rated_and_shown_when_no_copy_is_newer(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    await jobs.posting(FIRST, title="Writer", last_seen=START + timedelta(days=30))
    alone = await jobs.posting(SECOND)

    assert alone in await jobs.to_rate(person)
    await jobs.rate(person, alone, 4)
    assert await jobs.leads(person) == [(alone, 4)]


async def test_a_stale_copy_is_not_rated_in_place_of_a_live_one_that_was_tried(jobs: Jobs) -> None:
    person = await jobs.person()
    live = await jobs.posting(FIRST, last_seen=START + timedelta(days=30))
    await jobs.posting(SECOND)
    await jobs.rate(person, live, None)

    assert await jobs.to_rate(person) == []


async def test_a_board_is_stale_only_past_two_days_behind_the_newest(jobs: Jobs) -> None:
    person = await jobs.person()
    newest = START + timedelta(days=30)
    edge = newest - timedelta(days=2)
    late = await jobs.posting(FIRST, last_seen=edge)
    stale = await jobs.posting(FIRST, title="Writer", last_seen=edge - A_MOMENT)
    await jobs.posting(SECOND, last_seen=newest)
    writer = await jobs.posting(SECOND, title="Writer", last_seen=newest)

    assert sorted(await jobs.to_rate(person)) == [late, writer]
    for posting in (late, stale):
        await jobs.rate(person, posting, 4)
    assert sorted(await jobs.leads(person)) == [(late, 4), (writer, 4)]


async def test_boards_go_by_their_characters_and_not_by_the_databases_language(jobs: Jobs) -> None:
    # A language may put "quill" before "Quillfeather" and pass over a dash.
    # Python, which makes the same choice, does neither.
    person = await jobs.person()
    await jobs.posting(("ashby", "quill"), company="Quill")
    capital = await jobs.posting(("ashby", "Quillfeather"), company="Quill")
    await jobs.posting(("ashby", "quillb"), title="Writer", company="Quill")
    dashed = await jobs.posting(("ashby", "quill-c"), title="Writer", company="Quill")

    assert sorted(await jobs.to_rate(person)) == [capital, dashed]
    for rated in await jobs.still_to_rate(person):
        await jobs.rate(person, rated.posting_id, 3)
    assert sorted(await jobs.leads(person)) == [(capital, 3), (dashed, 3)]


async def test_the_database_and_python_put_the_boards_in_one_order(jobs: Jobs) -> None:
    person = await jobs.person()
    boards = {
        await jobs.posting(on, company="Ottermere"): on for on in (LAST, THIRD, SECOND, FIRST)
    }
    left = await jobs.still_to_rate(person)

    order = []
    while left:
        [shown] = await jobs.shown(person, [row.posting_id for row in left])
        assert [row.posting_id for row in one_board_each(left)] == [shown]
        assert [row.posting_id for row in asked_for_first(left, [])[0]] == [shown]
        order.append(boards[shown])
        left = [row for row in left if row.posting_id != shown]

    assert order == [FIRST, SECOND, THIRD, LAST]


@pytest.mark.parametrize("kind", ["applied", "passed"])
async def test_a_marked_job_is_neither_shown_nor_rated_again_on_any_board(
    jobs: Jobs, kind: str
) -> None:
    person, other = await jobs.person(), await jobs.person()
    marked = await jobs.posting(SECOND)
    await jobs.rate(person, marked)
    # Another opening of the job on the same board, which is nobody's twin there
    # and so would be rated and shown as a second lead.
    second_opening = await jobs.posting(SECOND)
    elsewhere = await jobs.posting(SECOND, location="Porto")
    assert await jobs.to_rate(person) == [elsewhere, second_opening]

    await jobs.mark(person, marked, kind)

    assert [left.posting_id for left in await jobs.still_to_rate(person)] == [elsewhere]
    assert await jobs.to_rate(person) == [elsewhere]
    assert len(await jobs.to_rate(other)) == 3

    await jobs.rate(person, second_opening)  # as if rated before the mark
    await jobs.rate(person, await jobs.posting(FIRST))
    assert await jobs.leads(person) == []


async def test_a_marked_job_listed_again_after_it_closed_does_not_come_back(jobs: Jobs) -> None:
    person = await jobs.person()
    marked = await jobs.posting(FIRST)
    await jobs.rate(person, marked)
    await jobs.mark(person, marked)
    await jobs.close(marked, START + timedelta(days=3))

    again = await jobs.posting(FIRST, seen=START + timedelta(days=200))
    assert await jobs.to_rate(person) == []

    await jobs.rate(person, again)  # as if rated before the mark
    assert await jobs.leads(person) == []


async def test_one_persons_rating_neither_spares_nor_shows_anothers(jobs: Jobs) -> None:
    rated, unrated = await jobs.person(), await jobs.person()
    first = await jobs.posting(FIRST)
    second = await jobs.posting(SECOND)
    await jobs.rate(rated, second, 5)

    assert await jobs.to_rate(unrated) == [first]
    assert await jobs.leads(unrated) == []


async def test_one_statement_can_ask_what_two_people_have_left(jobs: Jobs) -> None:
    rated, unrated = await jobs.person(), await jobs.person()
    await jobs.rate(rated, await jobs.posting(FIRST))

    left = [exists(select(still_to_be_rated(person))) for person in (rated, unrated)]
    async with jobs.engine.connect() as connection:
        [answers] = await connection.execute(select(*left))

    assert tuple(answers) == (False, True)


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


def listed(
    posting_id: int, on: tuple[str, str], *, job: str = "a job", fresh: bool = True
) -> Listed:
    return Listed(posting_id, job, *on, fresh)


def test_of_the_postings_left_for_one_job_those_on_the_first_board_are_kept() -> None:
    left = [listed(1, THIRD), listed(2, SECOND), listed(3, SECOND), listed(4, ("lever", "a"))]

    assert [kept.posting_id for kept in one_board_each(left)] == [2, 3]


def test_a_posting_dropped_before_the_choice_holds_back_no_other() -> None:
    left = [listed(1, FIRST), listed(2, SECOND)]

    assert one_board_each(left) == left[:1]
    assert one_board_each(left[1:]) == left[1:]


def test_a_stale_posting_is_set_aside_before_the_choice() -> None:
    live = listed(2, SECOND)

    assert one_board_each([listed(1, FIRST, fresh=False), live]) == [live]
    assert one_board_each([listed(1, FIRST, fresh=False)]) == []


def test_each_job_has_a_choice_of_its_own_and_the_order_given_is_kept() -> None:
    left = [listed(1, THIRD, job="b"), listed(2, FIRST, job="a"), listed(3, SECOND, job="c")]

    assert one_board_each(left) == left
    assert one_board_each([]) == []


def test_what_was_asked_for_goes_by_one_board_and_takes_its_copies_out_of_the_rest() -> None:
    asked = [listed(1, THIRD), listed(2, SECOND), listed(3, SECOND), listed(4, THIRD, job="b")]
    another_opening = listed(5, SECOND)
    copies = [listed(6, FIRST), listed(7, ("greenhouse", "a")), listed(8, FIRST, job="b")]
    another_job = listed(9, FIRST, job="c")

    chosen, rest = asked_for_first(asked, [*copies, another_opening, another_job])

    assert [row.posting_id for row in chosen] == [2, 3, 4]
    assert rest == [another_opening, another_job]


def test_a_stale_posting_asked_for_gives_way_only_to_another_asked_for() -> None:
    stale, live = listed(1, FIRST, fresh=False), listed(2, SECOND)

    assert asked_for_first([stale], [live]) == ([stale], [])
    assert asked_for_first([stale, live], []) == ([live], [])


async def test_each_of_many_jobs_at_once_is_chosen_by_its_own_boards(jobs: Jobs) -> None:
    person = await jobs.person()
    later = START + timedelta(days=30)
    expected: list[int] = []

    # Two openings on the first board left, and a twin after them.
    expected += [await jobs.posting(FIRST, title="One") for _ in range(2)]
    await jobs.posting(THIRD, title="One")
    # A stale first board.
    await jobs.posting(FIRST, title="Two")
    expected.append(await jobs.posting(THIRD, title="Two", last_seen=later))
    # Rated already, open and closed.
    await jobs.rate(person, await jobs.posting(THIRD, title="Three"), 2)
    await jobs.posting(FIRST, title="Three")
    closed = await jobs.posting(FIRST, title="Four")
    await jobs.rate(person, closed, 2)
    await jobs.close(closed)
    await jobs.posting(SECOND, title="Four")
    # An answer nobody could read on the first board, a stale and a live copy left.
    await jobs.rate(person, await jobs.posting(FIRST, title="Five", last_seen=later), None)
    await jobs.posting(SECOND, title="Five")
    expected.append(await jobs.posting(THIRD, title="Five", last_seen=later))
    # A second opening beside a rated one, with a twin that reads its rating.
    await jobs.rate(person, await jobs.posting(SECOND, title="Six"), 2)
    await jobs.posting(FIRST, title="Six")
    expected.append(await jobs.posting(SECOND, title="Six"))
    # Boards whose order depends on who sorts them.
    await jobs.posting(("ashby", "quillb"), title="Seven", company="Quill")
    expected.append(await jobs.posting(("ashby", "quill-c"), title="Seven", company="Quill"))

    assert sorted(await jobs.to_rate(person)) == expected
