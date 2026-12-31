import asyncio
import logging
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from planted_leads import LATER, START, Planted, Reader, client_for
from statements_sent import statements_sent

from job_board.leads import listing
from job_board.leads.listing import leads_statement
from job_board.leads.rank import lead_rank, places_read
from job_board.leads.search_request import LeadSearch, Sort
from job_board.leads.weights import DEFAULT_WEIGHTS

REFUSED_BODY = b'{"detail":"sign-in required"}'


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def leads_for(planted: Planted, reader: Reader) -> dict[str, Any]:
    async with client_for(planted.database_url) as client:
        response = await client.post("/leads/search", json={}, headers=reader.headers)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def answered_places(*cities: str, moving_for: tuple[str, ...] = ()) -> dict[str, Any]:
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

    assert await leads_for(planted, reader) == {"leads": [], "total": 0, "weighing": False}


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


async def test_a_board_only_links_name_is_in_the_leads_of_those_who_link_it_alone(
    planted: Planted,
) -> None:
    linker, other = planted.person(), planted.person()
    board = f"linked-{linker.id}"
    linked = planted.posting(title="Linked Engineer", board=board, named=False)
    beside = planted.posting(title="Harbour Engineer", board=board, named=False)
    planted.link(linker, linked)
    for posting, score in ((linked, 5), (beside, 4)):
        planted.score(linker, posting, score=score)
        planted.score(other, posting, score=score)
    planted.star(linker, beside)

    assert await leads_for(planted, other) == {"leads": [], "total": 0, "weighing": False}
    theirs = ranked(await leads_for(planted, linker))
    assert theirs == [(beside, 4, "A fair match."), (linked, 5, "A fair match.")]

    planted.take_back(linker)
    assert await leads_for(planted, linker) == {"leads": [], "total": 0, "weighing": False}

    # Their ratings and their star were kept, and come back with the board.
    planted.link(linker, linked)
    assert ranked(await leads_for(planted, linker)) == theirs


async def test_a_copy_someone_else_linked_never_takes_the_real_jobs_place(
    planted: Planted,
) -> None:
    linker, other = planted.person(), planted.person()
    company = f"Example {linker.id}"  # so that the two are one job, and no other test's
    linked = planted.posting(
        company=company, source="ashby", board=f"linked-{linker.id}", named=False
    )
    real = planted.posting(company=company, source="greenhouse")
    planted.link(linker, linked)
    for reader in (linker, other):
        planted.score(reader, linked, score=5, reason="Of the copy.")

    # Rated by the copy alone, the real job is a lead all the same.
    assert ranked(await leads_for(planted, linker)) == [(linked, 5, "Of the copy.")]
    assert ranked(await leads_for(planted, other)) == [(real, 5, "Of the copy.")]

    planted.score(other, real, score=2, reason="Of the job.")
    assert ranked(await leads_for(planted, other)) == [(real, 2, "Of the job.")]


async def test_orders_by_rank_then_score_then_newest_published_then_newest_seen_then_highest_id(
    planted: Planted,
) -> None:
    reader = planted.person()
    # A future date earns the same newness as today's, so with nothing else to
    # tell them apart these dated postings tie on rank whenever the test runs.
    today = datetime.now(UTC) + timedelta(days=1)
    # Planted out of order, so the answer's order cannot be that of insertion. Each one seen later
    # has the lower id, so only the time seen can put it first.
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


@pytest.mark.parametrize(
    ("reads", "asked"),
    [
        ("places_read", {}),  # for the rank
        ("found_for", {"place": "Boston"}),
        ("companies_named", {"company": "Lamp"}),
    ],
)
async def test_others_are_answered_while_a_persons_leads_are_read(
    planted: Planted, monkeypatch: pytest.MonkeyPatch, reads: str, asked: dict[str, str]
) -> None:
    reading, answered = threading.Event(), threading.Event()
    in_time: list[bool] = []

    read = getattr(listing, reads)

    def slow(*values: Any) -> Any:
        reading.set()
        in_time.append(answered.wait(timeout=5))  # on the service's own loop, nothing would set it
        return read(*values)

    monkeypatch.setattr(listing, reads, slow)
    reader = planted.person(answered_places("New York"))
    async with client_for(planted.database_url) as client:
        leads = asyncio.create_task(
            client.post("/leads/search", json=asked, headers=reader.headers)
        )
        await asyncio.to_thread(reading.wait, 5)
        other = await client.get("/health")
        answered.set()

        assert (await leads).status_code == 200
    assert other.status_code == 200
    assert in_time == [True]


async def test_one_persons_many_searches_wait_for_each_other_and_hold_up_nobody_else(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    searches = 20  # more than the 15 connections the service has for everybody
    entered: list[bool] = []
    first_entered, let_go = threading.Event(), threading.Event()

    def held(*values: Any) -> Any:
        entered.append(True)
        first_entered.set()
        let_go.wait(timeout=10)
        return places_read(*values)

    monkeypatch.setattr(listing, "places_read", held)
    reader = planted.person(answered_places("New York"))
    other = planted.person()
    async with client_for(planted.database_url) as client:
        sent = asyncio.gather(
            *(
                client.post("/leads/search", json={}, headers=reader.headers)
                for _ in range(searches)
            )
        )
        try:
            await asyncio.to_thread(first_entered.wait, 5)
            await asyncio.sleep(0.5)  # time for a second to enter, if nothing holds it back
            async with asyncio.timeout(1):
                me = await client.get("/me", headers=other.headers)
                health = await client.get("/health")
            together = len(entered)
        finally:
            let_go.set()
            found = await sent

    assert (me.status_code, health.status_code, together) == (200, 200, 1)
    assert [answer.status_code for answer in found] == [200] * searches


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
    caplog.set_level(logging.WARNING, logger="job_board.leads.listing")
    reader = planted.person({"pay": {"floor_usd": 98_765, "ask_usd": "plenty"}})
    posting = planted.posting()
    planted.score(reader, posting)

    body = await leads_for(planted, reader)

    assert [lead["posting_id"] for lead in body["leads"]] == [posting]
    said = [
        record.getMessage() for record in caplog.records if record.name == "job_board.leads.listing"
    ]
    assert said == [f"person {reader.id}: profile unreadable, leads ranked without it"]
    assert "98765" not in caplog.text and "plenty" not in caplog.text


@pytest.mark.parametrize("sort", ["best", "newest", "pay"])
def test_breaks_every_remaining_tie_by_the_highest_posting_id(sort: Sort) -> None:
    # Read from the statement, not from an answer: at these sizes PostgreSQL
    # may happen to list ties by id anyway, so no planted rows could show the
    # key missing every time.
    rank = lead_rank(DEFAULT_WEIGHTS, pay=None, places=None, now=START)
    statement = leads_statement(
        1, rank, LeadSearch(sort=sort), places=None, companies=None, now=START
    )
    standing = str(statement).split("row_number() OVER (ORDER BY", 2)[-1]
    order_by = standing.split(") AS standing", 1)[0]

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


@pytest.mark.parametrize("search", [{}, {"company": "Example Co"}])
async def test_a_search_sends_as_many_statements_for_a_hundred_leads_as_for_ten(
    planted: Planted, search: dict[str, str]
) -> None:
    sent = {}
    async with client_for(planted.database_url) as client:
        for count in (10, 100):
            reader = planted.person(answered_places("Fairview"))
            planted.leads(reader, count)
            with statements_sent() as statements:
                response = await client.post("/leads/search", json=search, headers=reader.headers)
            assert len(response.json()["leads"]) == count
            sent[count] = len(statements)

    assert sent[100] == sent[10]


async def test_the_places_of_the_leads_are_read_once_for_the_rank_and_the_search(
    planted: Planted,
) -> None:
    reader = planted.person(answered_places("Fairview"))
    fairview = planted.posting(location="Fairview")
    planted.score(reader, fairview)
    planted.leads(reader, 10)
    async with client_for(planted.database_url) as client:
        with statements_sent(holding="SELECT DISTINCT postings.location") as statements:
            response = await client.post(
                "/leads/search", json={"place": "Fairview"}, headers=reader.headers
            )

    assert [lead["posting_id"] for lead in response.json()["leads"]] == [fairview]
    assert len(statements) == 1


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


@pytest.mark.parametrize(
    ("written", "long", "quick"),
    [(0, 0, True), (1, 0, True), (1, 1, False), (2, 0, False), (2, 1, False), (None, None, None)],
)
async def test_a_lead_is_quick_to_apply_to_with_one_short_written_answer_at_most(
    planted: Planted, written: int | None, long: int | None, quick: bool | None
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    planted.form(posting, written, long)

    [lead] = (await leads_for(planted, reader))["leads"]

    assert lead["quick_apply"] is quick


async def test_a_lead_speaks_of_the_form_on_its_own_board_and_no_other_boards(
    planted: Planted,
) -> None:
    reader = planted.person()
    shown = planted.posting()
    twin = planted.posting(board="example-two", source="lever")
    planted.score(reader, shown)
    planted.form(twin, 0, 0)

    body = await leads_for(planted, reader)
    assert [(lead["posting_id"], lead["quick_apply"]) for lead in body["leads"]] == [(shown, None)]
    assert body["total"] == 1

    planted.change(shown, closed_at=LATER)
    body = await leads_for(planted, reader)
    assert [(lead["posting_id"], lead["quick_apply"]) for lead in body["leads"]] == [(twin, True)]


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
            "own_fit": None,
            "fit": 92,
            "matches": ["Eight years of Go", "Led a platform team"],
            "gaps": [],
            "pay_ask": 210_000,
            "posted_pay_low": 180_000,
            "posted_pay_high": 220_000,
            "workplace": "hybrid",
            "starred": False,
            "quick_apply": None,
            "has_brief": False,
            "has_resume": False,
            "changed_since_rated": False,
            "still_weighing": None,
            "noted": False,
            "keeps_documents": False,
            "closed_at": None,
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
            "own_fit": None,
            "fit": None,
            "matches": None,
            "gaps": None,
            "pay_ask": None,
            "posted_pay_low": None,
            "posted_pay_high": None,
            "workplace": None,
            "starred": False,
            "quick_apply": None,
            "has_brief": False,
            "has_resume": False,
            "changed_since_rated": False,
            "still_weighing": None,
            "noted": False,
            "keeps_documents": False,
            "closed_at": None,
        },
    ]
    assert body["total"] == 2


@pytest.mark.parametrize(
    ("dated", "changed"),
    [
        (LATER + timedelta(seconds=1), True),
        (LATER, False),
        (None, False),  # as of every source but Greenhouse, so it says nothing of a change
    ],
)
async def test_a_lead_says_whether_its_board_dates_a_change_after_the_rating(
    planted: Planted, dated: datetime | None, changed: bool
) -> None:
    reader = planted.person()
    posting = planted.posting(location="Remote")
    planted.score(reader, posting, scored_at=LATER)
    planted.change(posting, location="London", source_updated_at=dated)

    [lead] = (await leads_for(planted, reader))["leads"]

    assert (lead["location"], lead["changed_since_rated"]) == ("London", changed)
    assert ranked({"leads": [lead]}) == [(posting, 3, "A fair match.")]  # it is not rated anew


async def test_a_lead_on_another_board_is_dated_by_the_posting_shown(planted: Planted) -> None:
    reader = planted.person()
    rated = planted.posting()
    shown = planted.posting(board="example-two")
    planted.score(reader, rated, scored_at=LATER)
    planted.change(rated, closed_at=LATER, source_updated_at=LATER + timedelta(days=1))

    async def seen() -> list[tuple[int, bool]]:
        leads = (await leads_for(planted, reader))["leads"]
        return [(lead["posting_id"], lead["changed_since_rated"]) for lead in leads]

    assert await seen() == [(shown, False)]
    planted.change(shown, source_updated_at=LATER + timedelta(days=1))
    assert await seen() == [(shown, True)]


async def test_a_posting_listed_after_the_rating_it_reads_is_not_called_changed(
    planted: Planted,
) -> None:
    reader = planted.person()
    # A source that dates no change, then the same job on a board that dates them all.
    rated = planted.posting(source="lever")
    planted.score(reader, rated, scored_at=LATER)
    listed = LATER + timedelta(days=19)
    planted.change(rated, closed_at=listed)
    shown = planted.posting(seen=listed)

    [lead] = (await leads_for(planted, reader))["leads"]

    assert (lead["posting_id"], lead["changed_since_rated"]) == (shown, False)


async def test_refuses_a_request_without_a_session_token_before_the_database(
    closed_port: int,
) -> None:
    unreachable = f"postgresql://job_board:s3cret@127.0.0.1:{closed_port}/job_board"
    async with client_for(unreachable) as client:
        response = await client.post("/leads/search", json={})

    assert response.status_code == 401
    assert response.content == REFUSED_BODY
