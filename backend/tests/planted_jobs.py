"""Jobs listed on one board or several, or added by one person: what is left to rate, what is shown.

``jobs`` first empties the tables of its file's own database, since both questions read every
open posting. Every posting is the same job unless the test says otherwise.
"""

import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import aliased

from job_board.database import make_sessionmaker
from job_board.leads.listing import leads_statement
from job_board.leads.rank import lead_rank
from job_board.leads.search_request import LeadSearch
from job_board.leads.weights import DEFAULT_WEIGHTS
from job_board.models import DroppedPosting, Posting
from job_board.postings.duplicates import (
    is_theirs_to_act_on,
    rating_read,
    shown_among,
    still_to_be_rated,
    twins,
)
from job_board.profiles.profile import Profile
from job_board.scoring.selection import select_batch

START = datetime(2026, 9, 1, tzinfo=UTC)
# In the order that ``job_board.postings.duplicates`` gives boards: by source, then by board,
# with Jobicy, which lists other employers' jobs, after every employer's own.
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


class Batch(NamedTuple):
    """What a run would rate, how many it would count as outside the search, and what it drops."""

    postings: list[int]
    outside: int
    dropped: list[int]


class Jobs:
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
        """First seen at ``seen``, and last seen then too unless said otherwise.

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

    async def added(
        self,
        person: int,
        *,
        title: str = "Data Engineer",
        location: str | None = "Lisbon",
        found: datetime = START,
        with_text: bool = True,
    ) -> int:
        """A job that the person added, with the words of one on ``FIRST`` and the boards after."""
        return await self._run(
            "INSERT INTO postings (source, person_id, board, external_id, title, company_name, "
            "location, url, content_html, first_seen_at, last_seen_at) VALUES ('own', :person, "
            "'', :external, :title, 'Ottermere', :location, '', :content, :found, :found) "
            "RETURNING id",
            person=person,
            external=secrets.token_hex(8),
            title=title,
            location=location,
            content="<p>The work, as they pasted it.</p>" if with_text else None,
            found=found,
        )

    async def reword(self, posting: int, title: str) -> None:
        await self._run(
            "UPDATE postings SET title = :title WHERE id = :id RETURNING id",
            title=title,
            id=posting,
        )

    async def link(self, person: int, posting: int) -> None:
        await self._run(
            "INSERT INTO pasted_links (person_id, source, board, external_id) "
            "SELECT :person, source, board, external_id FROM postings WHERE id = :id RETURNING id",
            person=person,
            id=posting,
        )

    async def close(self, posting: int, at: datetime = START + timedelta(days=9)) -> None:
        await self._run(
            "UPDATE postings SET closed_at = :at WHERE id = :id RETURNING id", at=at, id=posting
        )

    async def rate(self, person: int, posting: int, score: int | None = 3) -> None:
        """With no score, an answer that could not be read."""
        await self._run(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) VALUES "
            "(:person, :posting, :outcome, :score, :reason, 'a-model') RETURNING id",
            person=person,
            posting=posting,
            outcome="unreadable" if score is None else "scored",
            score=score,
            reason=None if score is None else "A fair match.",
        )

    async def make_wait(self, person: int, posting: int) -> None:
        """As a request that brought no rating does, for a day."""
        await self._run(
            "INSERT INTO unrated_requests (person_id, posting_id, reason, posting_waits) "
            "VALUES (:person, :posting, 'timeout', true) RETURNING id",
            person=person,
            posting=posting,
        )

    async def mark(self, person: int, posting: int, kind: str = "passed") -> None:
        await self._run(
            "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
            "VALUES (:person, :posting, :kind, '{}') RETURNING id",
            person=person,
            posting=posting,
            kind=kind,
        )

    async def batch(self, person: int) -> Batch:
        """The next batch of someone who searches for these titles, none of it kept."""
        numbers = ["One", "Two", "Three", "Four", "Five", "Six", "Seven"]
        anyone = Profile(target_titles=["Data Engineer", "Writer", *numbers])
        dropped = select(DroppedPosting.posting_id).where(DroppedPosting.person_id == person)
        async with make_sessionmaker(self.engine)() as session:
            batch = await select_batch(session, person, anyone, 25)
            return Batch(
                [chosen.id for chosen in batch.postings],
                batch.outside.total(),
                sorted(await session.scalars(dropped)),
            )

    async def to_rate(self, person: int) -> list[int]:
        return (await self.batch(person)).postings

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

    async def theirs_to_act_on(self, person: int, postings: list[int]) -> list[int]:
        async with make_sessionmaker(self.engine)() as session:
            return [one for one in postings if await is_theirs_to_act_on(session, person, one)]

    async def leads(self, person: int, *, closed: bool = False) -> list[tuple[int, int | None]]:
        """Each lead of theirs in order, with the score it reads, if it has one."""
        rank = lead_rank(DEFAULT_WEIGHTS, pay=None, places=None, now=START)
        async with self.engine.connect() as connection:
            statement = leads_statement(
                person, rank, LeadSearch(closed=closed), places=None, companies=None, now=START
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
