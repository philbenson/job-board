import asyncio
import json
import logging
import secrets
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from session_tokens import claims, signed
from settings_for_tests import make_settings
from sqlalchemy import create_engine, text

from job_board.app import create_app
from job_board.lead_rank import PlacesRead, lead_rank, places_read
from job_board.lead_weights import DEFAULT_WEIGHTS
from job_board.leads import leads_statement

REFUSED_BODY = b'{"detail":"sign-in required"}'
START = datetime(2026, 9, 1, 12, tzinfo=UTC)
LATER = START + timedelta(days=1)


@asynccontextmanager
async def client_for(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings(database_url=database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@dataclass(frozen=True)
class Reader:
    """A person already in the table, and the session token that names them."""

    id: int
    headers: dict[str, str]


class Planted:
    """The people, postings and scores one test adds, all removed after it."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = create_engine(database_url)
        self.people: list[int] = []
        self.postings: list[int] = []

    def _one(self, sql: str, **values: Any) -> int:
        with self.engine.begin() as connection:
            found: int = connection.execute(text(sql), values).scalar_one()
        return found

    def person(self, profile: dict[str, Any] | None = None) -> Reader:
        clerk_user_id = f"user_{secrets.token_hex(12)}"
        person_id = self._one(
            "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id", user=clerk_user_id
        )
        self.people.append(person_id)
        if profile is not None:
            self._one(
                "INSERT INTO profiles (person_id, document) "
                "VALUES (:person, CAST(:document AS jsonb)) RETURNING person_id",
                person=person_id,
                document=json.dumps(profile),
            )
        token = signed(claims(sub=clerk_user_id))
        return Reader(person_id, {"Authorization": f"Bearer {token}"})

    def posting(
        self,
        *,
        title: str = "Staff Engineer",
        company: str | None = "Example Co",
        board: str = "example",
        location: str | None = "Remote",
        url: str = "https://boards.example.com/jobs/1",
        workplace: str | None = None,
        published: datetime | None = START,
        seen: datetime = START,
        closed: bool = False,
        source: str = "greenhouse",
    ) -> int:
        posting_id = self._one(
            "INSERT INTO postings (source, board, external_id, title, company_name, location, "
            "url, content_html, workplace, first_published_at, source_updated_at, first_seen_at, "
            "last_seen_at, closed_at) VALUES (:source, :board, :external, :title, "
            ":company, :location, :url, '<p>Build the platform.</p>', :workplace, :published, "
            ":seen, :seen, :seen, CASE WHEN :closed THEN now() END) RETURNING id",
            source=source,
            board=board,
            external=str(secrets.randbelow(10**12)),
            title=title,
            company=company,
            location=location,
            url=url,
            workplace=workplace,
            published=published,
            seen=seen,
            closed=closed,
        )
        self.postings.append(posting_id)
        return posting_id

    def score(
        self,
        reader: Reader,
        posting_id: int,
        *,
        score: int | None = 3,
        reason: str | None = "A fair match.",
        outcome: str = "scored",
        scored_at: datetime = LATER,
        **details: Any,
    ) -> None:
        """One rating; with no details it is one made before they were asked for."""
        columns = "".join(f", {name}" for name in details)
        values = "".join(f", :{name}" for name in details)
        self._one(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model, scored_at"
            f"{columns}) VALUES (:person, :posting, :outcome, :score, :reason, 'a-model', "
            f":scored_at{values}) RETURNING id",
            person=reader.id,
            posting=posting_id,
            outcome=outcome,
            score=score,
            reason=reason,
            scored_at=scored_at,
            **details,
        )

    def remove(self) -> None:
        # Each person's scores go with them, and each posting's with it.
        with self.engine.begin() as connection:
            connection.execute(
                text("DELETE FROM people WHERE id = ANY(:ids)"), {"ids": self.people}
            )
            connection.execute(
                text("DELETE FROM postings WHERE id = ANY(:ids)"), {"ids": self.postings}
            )
        self.engine.dispose()


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def leads_for(planted: Planted, reader: Reader) -> dict[str, Any]:
    async with client_for(planted.database_url) as client:
        response = await client.get("/leads", headers=reader.headers)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def answered_places(*cities: str, moving_for: tuple[str, ...] = ()) -> dict[str, Any]:
    """A profile that answers the question about places alone."""
    return {
        "places": {
            "remote_ok": True,
            "offices": [{"city": city, "days_a_week": 3} for city in cities],
            "states": [],
            "will_relocate": False,
            "relocate_for": list(moving_for),
        }
    }


def ranked(body: dict[str, Any]) -> list[tuple[int, int, str]]:
    return [(lead["posting_id"], lead["score"], lead["reason"]) for lead in body["leads"]]


def with_times_read(lead: dict[str, Any]) -> dict[str, Any]:
    # Compared as instants, so the database server's time zone cannot matter.
    return {
        **lead,
        "published_at": lead["published_at"] and datetime.fromisoformat(lead["published_at"]),
        "scored_at": datetime.fromisoformat(lead["scored_at"]),
    }


async def test_answers_no_leads_for_someone_with_no_scores(planted: Planted) -> None:
    reader = planted.person()
    planted.posting()

    assert await leads_for(planted, reader) == {"leads": [], "total": 0}


async def test_each_person_sees_only_the_leads_scored_for_them_with_their_own_scores(
    planted: Planted,
) -> None:
    first, second = planted.person(), planted.person()
    shared, only_first, only_second = planted.posting(), planted.posting(), planted.posting()
    planted.score(first, shared, score=5, reason="Right on target.")
    planted.score(first, only_first, score=2, reason="A stretch.")
    planted.score(second, shared, score=1, reason="Another field.")
    planted.score(second, only_second, score=4, reason="A close match.")

    first_sees = await leads_for(planted, first)
    second_sees = await leads_for(planted, second)

    assert ranked(first_sees) == [(shared, 5, "Right on target."), (only_first, 2, "A stretch.")]
    assert ranked(second_sees) == [
        (only_second, 4, "A close match."),
        (shared, 1, "Another field."),
    ]
    assert first_sees["total"] == second_sees["total"] == 2


async def test_leaves_out_unreadable_ratings_and_closed_postings(planted: Planted) -> None:
    reader = planted.person()
    kept, unreadable, closed = planted.posting(), planted.posting(), planted.posting(closed=True)
    planted.score(reader, kept)
    planted.score(reader, unreadable, outcome="unreadable", score=None, reason=None)
    planted.score(reader, closed, score=5)

    body = await leads_for(planted, reader)

    assert ranked(body) == [(kept, 3, "A fair match.")]
    assert body["total"] == 1


async def test_orders_by_rank_then_score_then_newest_published_then_newest_seen_then_highest_id(
    planted: Planted,
) -> None:
    reader = planted.person()
    # A future date earns the same newness as today's, so with nothing else to
    # tell them apart these dated postings tie on rank whenever the test runs.
    today = datetime.now(UTC) + timedelta(days=1)
    # Planted out of order, so the answer's order cannot be the order of
    # insertion, and each one seen later has the lower id, so only the time
    # seen can put it first.
    undated_seen_later = planted.posting(published=None, seen=LATER)
    seen_later = planted.posting(published=today, seen=LATER)
    least_fit = planted.posting(published=today + timedelta(days=9))
    undated = planted.posting(published=None, seen=START)
    lower_id = planted.posting(published=today, seen=START)
    lower_score = planted.posting(published=today + timedelta(days=9))
    newest = planted.posting(published=today + timedelta(days=1))
    higher_id = planted.posting(published=today, seen=START)
    best_fit = planted.posting(published=today, seen=START - timedelta(days=9))
    planted.score(reader, best_fit, score=3, fit=90)
    planted.score(reader, lower_score, score=2, fit=50)
    planted.score(reader, least_fit, score=5, fit=0)
    for posting in (undated, lower_id, newest, undated_seen_later, higher_id, seen_later):
        planted.score(reader, posting, score=3, fit=50)

    body = await leads_for(planted, reader)

    # Fit, newness, pay, place: 35 x fit + 25 + 15 x 0.4 + 15 x 0.5, over 90.
    assert [(lead["posting_id"], lead["rank"]) for lead in body["leads"]] == [
        (best_fit, 78),
        (newest, 62),
        (seen_later, 62),
        (higher_id, 62),
        (lower_id, 62),
        (lower_score, 62),
        (undated_seen_later, 44),
        (undated, 44),
        (least_fit, 43),
    ]


async def test_an_old_score_takes_its_place_among_new_ratings(planted: Planted) -> None:
    reader = planted.person()
    below, old, above = planted.posting(), planted.posting(), planted.posting()
    planted.score(reader, below, score=4, fit=74)
    planted.score(reader, old, score=4)  # stands in for a fit of 75
    planted.score(reader, above, score=4, fit=76)

    body = await leads_for(planted, reader)

    assert [(lead["posting_id"], lead["fit"]) for lead in body["leads"]] == [
        (above, 76),
        (old, None),
        (below, 74),
    ]


async def test_ranks_by_the_persons_own_pay_and_places(planted: Planted) -> None:
    paid_for = planted.person({"pay": {"floor_usd": 100_000, "ask_usd": 140_000}})
    placed = planted.person(answered_places("Fairview"))
    high_pay = planted.posting(location="Lakeside, OH")
    near = planted.posting(location="Fairview, OH")
    for reader in (paid_for, placed):
        planted.score(reader, high_pay, fit=50, workplace="hybrid", posted_pay_high=150_000)
        planted.score(reader, near, fit=50, workplace="hybrid", posted_pay_high=90_000)

    for reader, best_first in ((paid_for, [high_pay, near]), (placed, [near, high_pay])):
        body = await leads_for(planted, reader)
        assert [lead["posting_id"] for lead in body["leads"]] == best_first


@pytest.mark.parametrize(
    ("typed", "location"),
    [("Boston, MA", "Boston, Massachusetts"), ("New York", "Brooklyn, NY")],
)
async def test_an_office_in_or_around_the_persons_city_ranks_above_one_elsewhere(
    planted: Planted, typed: str, location: str
) -> None:
    reader = planted.person(answered_places(typed))
    near = planted.posting(title="Staff Engineer", location=location)
    elsewhere = planted.posting(title="Platform Engineer", location="Denver, CO")
    for posting in (near, elsewhere):
        planted.score(reader, posting, fit=50, workplace="hybrid")

    body = await leads_for(planted, reader)

    assert [lead["posting_id"] for lead in body["leads"]] == [near, elsewhere]


async def test_a_place_of_100_000_characters_is_not_near_and_its_neighbor_is(
    planted: Planted,
) -> None:
    reader = planted.person(answered_places("New York"))
    near = planted.posting(title="Staff Engineer", location="New York, NY")
    # Seen last, so it would be first if the two tied.
    endless = planted.posting(
        title="Platform Engineer", location="New York, NY; " * 7_200, seen=LATER
    )
    for posting in (near, endless):
        planted.score(reader, posting, fit=50, workplace="hybrid")

    body = await leads_for(planted, reader)

    assert [lead["posting_id"] for lead in body["leads"]] == [near, endless]


async def test_others_are_answered_while_a_persons_places_are_read(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    reading, answered = threading.Event(), threading.Event()
    in_time: list[bool] = []

    def slow(*values: Any) -> PlacesRead:
        reading.set()
        in_time.append(answered.wait(timeout=5))  # on the service's own loop, nothing sets it
        return places_read(*values)

    monkeypatch.setattr("job_board.leads.places_read", slow)
    reader = planted.person(answered_places("New York"))
    async with client_for(planted.database_url) as client:
        leads = asyncio.create_task(client.get("/leads", headers=reader.headers))
        await asyncio.to_thread(reading.wait, 5)
        other = await client.get("/health")
        answered.set()

        assert (await leads).status_code == 200
    assert other.status_code == 200
    assert in_time == [True]


async def test_a_company_to_move_for_is_found_however_a_board_writes_it(planted: Planted) -> None:
    reader = planted.person(answered_places(moving_for=("Acme Robotics",)))
    wanted = [
        planted.posting(title="Staff Engineer", company="Acme Robotics, Inc.", location="Denver"),
        planted.posting(
            title="Platform Engineer", company=None, board="acmerobotics", location="Denver"
        ),
        planted.posting(
            title="Data Engineer", company=None, board="acme-robotics", location="Denver"
        ),
    ]
    # Seen last, so it would be first if all four tied.
    other = planted.posting(company="Other Co", location="Denver", seen=LATER)
    for posting in (*wanted, other):
        planted.score(reader, posting, fit=50, workplace="hybrid")

    body = await leads_for(planted, reader)

    best_first = [lead["posting_id"] for lead in body["leads"]]
    assert set(best_first[:3]) == set(wanted)
    assert best_first[3:] == [other]


async def test_a_persons_weights_order_their_own_leads_and_nobody_elses(planted: Planted) -> None:
    tuned, untouched = planted.person(), planted.person()
    best_fit = planted.posting(published=None)
    newest = planted.posting(published=datetime.now(UTC))
    for reader in (tuned, untouched):
        planted.score(reader, best_fit, score=5, fit=90)
        planted.score(reader, newest, score=3, fit=45)
    before = await leads_for(planted, untouched)

    async with client_for(planted.database_url) as client:
        saved = await client.put(
            "/lead-weights",
            headers=tuned.headers,
            json={"fit": 100, "newness": 0, "pay": 0, "place": 0},
        )
        assert saved.status_code == 200
    theirs = await leads_for(planted, tuned)

    # By the defaults the newest is first: 35 x 0.45 + 25 against 35 x 0.9 + 25 x 0.35.
    assert [lead["posting_id"] for lead in before["leads"]] == [newest, best_fit]
    assert [(lead["posting_id"], lead["rank"]) for lead in theirs["leads"]] == [
        (best_fit, 90),
        (newest, 45),
    ]
    assert await leads_for(planted, untouched) == before


async def test_lists_the_leads_of_someone_whose_profile_cannot_be_read(
    planted: Planted, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="job_board.leads")
    reader = planted.person({"pay": {"floor_usd": 98_765, "ask_usd": "plenty"}})
    posting = planted.posting()
    planted.score(reader, posting)

    body = await leads_for(planted, reader)

    assert [lead["posting_id"] for lead in body["leads"]] == [posting]
    said = [record.getMessage() for record in caplog.records if record.name == "job_board.leads"]
    assert said == [f"person {reader.id}: profile unreadable, leads ranked without it"]
    assert "98765" not in caplog.text and "plenty" not in caplog.text


def test_breaks_every_remaining_tie_by_the_highest_posting_id() -> None:
    # Read from the statement, not from an answer: at these sizes PostgreSQL
    # may happen to list ties by id anyway, so no planted rows could show the
    # key missing every time.
    rank = lead_rank(DEFAULT_WEIGHTS, pay=None, places=None, now=START)
    compiled = str(leads_statement(1, rank))
    order_by = compiled.rsplit("ORDER BY", 1)[1].split("LIMIT", 1)[0].strip()

    assert order_by.endswith("postings.id DESC")


async def test_answers_the_best_100_and_counts_every_lead(planted: Planted) -> None:
    reader = planted.person()
    # The newest posting, so only its score can put it last.
    worst = planted.posting(published=LATER)
    planted.score(reader, worst, score=1)
    for _ in range(100):
        planted.score(reader, planted.posting(), score=3)

    body = await leads_for(planted, reader)

    assert len(body["leads"]) == 100
    assert worst not in [lead["posting_id"] for lead in body["leads"]]
    assert body["total"] == 101


@pytest.mark.parametrize(
    ("source", "rating", "shown"),
    [("remote", None, "remote"), ("remote", "on-site", "remote"), (None, "hybrid", "hybrid")],
)
async def test_shows_the_job_boards_own_workplace_or_else_the_ratings(
    planted: Planted, source: str | None, rating: str | None, shown: str
) -> None:
    reader = planted.person()
    planted.score(reader, planted.posting(workplace=source), workplace=rating)

    [lead] = (await leads_for(planted, reader))["leads"]

    assert lead["workplace"] == shown


async def test_a_rating_read_from_a_closed_copy_keeps_the_open_ones_place_and_date(
    planted: Planted,
) -> None:
    reader = planted.person(answered_places("Fairview"))
    rated = planted.posting(board="first", workplace="on-site", closed=True)
    shown = planted.posting(board="second", workplace="remote", published=LATER)
    planted.score(reader, rated, fit=50, workplace="on-site", office_days=5, posted_pay_high=1000)
    async with client_for(planted.database_url) as client:
        only_place = {"fit": 0, "newness": 0, "pay": 0, "place": 100}
        await client.put("/lead-weights", headers=reader.headers, json=only_place)

    [lead] = (await leads_for(planted, reader))["leads"]

    assert lead["posting_id"] == shown
    assert with_times_read(lead)["published_at"] == LATER
    assert (lead["workplace"], lead["rank"]) == ("remote", 100)
    assert (lead["fit"], lead["posted_pay_high"]) == (50, 1000)


async def test_answers_each_leads_fields_naming_the_board_when_no_company_is_given(
    planted: Planted,
) -> None:
    reader = planted.person()
    named = planted.posting(
        title="Platform Lead",
        company="Example Co",
        location="Remote",
        url="https://boards.example.com/jobs/7",
        published=START,
        source="jobicy",
    )
    unnamed = planted.posting(
        title="Staff Engineer",
        company=None,
        board="example-board",
        location=None,
        url="https://boards.example.com/jobs/8",
        published=None,
    )
    planted.score(
        reader,
        named,
        score=5,
        reason="Right on target.",
        scored_at=LATER,
        fit=92,
        matches=["Eight years of Go", "Led a platform team"],
        gaps=[],
        pay_ask=210_000,
        posted_pay_low=180_000,
        posted_pay_high=220_000,
        workplace="hybrid",
        office_days=2,
    )
    planted.score(
        reader, unnamed, score=2, reason="A stretch.", scored_at=LATER + timedelta(hours=1)
    )

    body = await leads_for(planted, reader)

    # The rank moves with the day, so it is checked where its arithmetic is.
    assert all(isinstance(lead.pop("rank"), int) for lead in body["leads"])
    assert [with_times_read(lead) for lead in body["leads"]] == [
        {
            "posting_id": named,
            "title": "Platform Lead",
            "company": "Example Co",
            "location": "Remote",
            "url": "https://boards.example.com/jobs/7",
            "source": "jobicy",
            "published_at": START,
            "score": 5,
            "reason": "Right on target.",
            "scored_at": LATER,
            "fit": 92,
            "matches": ["Eight years of Go", "Led a platform team"],
            "gaps": [],
            "pay_ask": 210_000,
            "posted_pay_low": 180_000,
            "posted_pay_high": 220_000,
            "workplace": "hybrid",
        },
        {
            "posting_id": unnamed,
            "title": "Staff Engineer",
            "company": "example-board",
            "location": None,
            "url": "https://boards.example.com/jobs/8",
            "source": "greenhouse",
            "published_at": None,
            "score": 2,
            "reason": "A stretch.",
            "scored_at": LATER + timedelta(hours=1),
            "fit": None,
            "matches": None,
            "gaps": None,
            "pay_ask": None,
            "posted_pay_low": None,
            "posted_pay_high": None,
            "workplace": None,
        },
    ]
    assert body["total"] == 2


async def test_refuses_a_request_without_a_session_token_before_the_database(
    closed_port: int,
) -> None:
    unreachable = f"postgresql://job_board:s3cret@127.0.0.1:{closed_port}/job_board"
    async with client_for(unreachable) as client:
        response = await client.get("/leads")

    assert response.status_code == 401
    assert response.content == REFUSED_BODY
