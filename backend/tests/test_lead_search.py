"""What a person can ask of their leads: filters, orders, groups and the pages past the first."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import groupby
from typing import Any

import pytest
from planted_leads import LATER, START, Planted, Reader, client_for
from sqlalchemy import ColumnElement, literal, text
from sqlalchemy.exc import DBAPIError

from job_board.leads.search_request import conditions


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def search(planted: Planted, reader: Reader, **asked: Any) -> dict[str, Any]:
    async with client_for(planted.database_url) as client:
        response = await client.post("/leads/search", json=asked, headers=reader.headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def found(planted: Planted, reader: Reader, **asked: Any) -> list[int]:
    """The postings on the first page, which holds them all."""
    body = await search(planted, reader, **asked)
    assert body["total"] == len(body["leads"])
    return [lead["posting_id"] for lead in body["leads"]]


def lead(planted: Planted, reader: Reader, score: int = 3, **posting: Any) -> int:
    """A posting of a title no other has, so that no two are one job, rated for the reader."""
    title = f"Keeper of Lamp {len(planted.postings)}"
    posting_id = planted.posting(**{"title": title, **posting})
    planted.score(reader, posting_id, score=score)
    return posting_id


def star(planted: Planted, reader: Reader, *postings: int) -> None:
    with planted.engine.begin() as connection:
        for posting_id in postings:
            connection.execute(
                text("INSERT INTO lead_stars (person_id, posting_id) VALUES (:person, :posting)"),
                {"person": reader.id, "posting": posting_id},
            )


async def test_finds_leads_by_where_the_work_is_done(planted: Planted) -> None:
    reader = planted.person()
    remote = lead(planted, reader, workplace="remote", score=5)
    on_site = lead(planted, reader, workplace="on-site", score=4)
    # Only the rating says so, as the page shows it.
    hybrid = planted.posting(title="Harbour Pilot")
    planted.score(reader, hybrid, score=3, workplace="hybrid")
    lead(planted, reader)  # nothing says where

    assert await found(planted, reader, workplaces=["remote"]) == [remote]
    assert await found(planted, reader, workplaces=["hybrid"]) == [hybrid]
    assert set(await found(planted, reader, workplaces=["hybrid", "on-site"])) == {hybrid, on_site}
    assert len(await found(planted, reader, workplaces=[])) == 4


async def test_a_city_finds_its_suburbs_and_a_state_its_cities(planted: Planted) -> None:
    reader = planted.person()
    city = lead(planted, reader, location="New York, NY", score=5)
    suburb = lead(planted, reader, location="Jersey City, NJ", score=4)
    elsewhere = lead(planted, reader, location="Buffalo, NY", score=3)
    remote = lead(planted, reader, location="Remote", score=2)
    lead(planted, reader, location=None)

    assert await found(planted, reader, place="new york") == [city, suburb]
    assert await found(planted, reader, place=" NY ") == [city, elsewhere]
    assert await found(planted, reader, place="remote") == [remote]
    assert await found(planted, reader, place="Atlantis") == []


async def test_remote_finds_what_is_marked_remote_whatever_place_it_names(
    planted: Planted,
) -> None:
    reader = planted.person()
    austin = lead(planted, reader, location="Austin, TX", workplace="remote", score=5)
    nowhere = lead(planted, reader, location=None, workplace="remote", score=4)
    # Only the rating says so, as the page shows it.
    rated = planted.posting(title="Harbour Pilot", location="United States")
    planted.score(reader, rated, score=3, workplace="remote")
    abroad = lead(planted, reader, location="Toronto, Canada", workplace="remote", score=2)
    hybrid = lead(planted, reader, location="Austin, TX", workplace="hybrid", score=1)

    assert await found(planted, reader, place="Remote") == [austin, nowhere, rated, abroad]
    assert await found(planted, reader, place="Remote, Austin") == [austin]
    assert await found(planted, reader, place="Remote, US") == [austin, rated]
    assert await found(planted, reader, place="Austin") == [austin, hybrid]


async def test_finds_a_company_by_any_part_of_its_name_as_the_page_shows_it(
    planted: Planted,
) -> None:
    reader = planted.person()
    named = lead(planted, reader, company="Example Lamp Works", score=5)
    by_board = lead(planted, reader, company=None, board="lampworks", score=4)
    sign = lead(planted, reader, company="100% Oil", score=3)

    assert await found(planted, reader, company="LAMP") == [named, by_board]
    assert await found(planted, reader, company="lamp works") == [named]
    # Neither sign is a pattern that matches anything.
    assert await found(planted, reader, company="%") == [sign]
    assert await found(planted, reader, company="_") == []


async def test_finds_a_company_whatever_its_accents_and_apostrophes(planted: Planted) -> None:
    reader = planted.person()
    accented = lead(planted, reader, company="Café Lumière", score=5)
    curly = lead(planted, reader, company="O\u2019Hara & Sons", score=4)

    assert await found(planted, reader, company="cafe lumiere") == [accented]
    assert await found(planted, reader, company="CAFÉ") == [accented]
    assert await found(planted, reader, company="o'hara") == [curly]
    # Nothing is left of it to look for.
    assert await found(planted, reader, company="'") == []


@pytest.mark.parametrize(
    ("typed", "company"),
    [
        *(("orsted", "Ørsted"), ("maersk", "Mærsk"), ("ilovoda", "Iłovođa"), ("coeur", "Cœur")),
        *(("Østerlund", "Osterlund"), ("o'reilly", "O\u2018Reilly"), ("o\u2019reilly", "O`Reilly")),
        ("acme", "Ac\u00adme"),
    ],
)
async def test_finds_a_company_by_the_plain_letters_of_its_name(
    planted: Planted, typed: str, company: str
) -> None:
    reader = planted.person()
    named = lead(planted, reader, company=company, score=5)
    lead(planted, reader, company="Otter Hill", score=4)

    assert await found(planted, reader, company=typed) == [named]


async def test_finds_a_place_by_the_plain_letters_of_its_name(planted: Planted) -> None:
    reader = planted.person()
    lodz = lead(planted, reader, location="Łódź, Poland", score=5)
    wroclaw = lead(planted, reader, location="Wrocław, Poland", score=4)

    assert await found(planted, reader, place="Lodz") == [lodz]
    assert await found(planted, reader, place="wroclaw") == [wroclaw]


async def test_a_search_that_fails_says_nothing_of_what_was_looked_for(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(*values: Any) -> list[ColumnElement[bool]]:
        return [*conditions(*values), literal(1) / literal(0) == 1]

    monkeypatch.setattr("job_board.leads.listing.conditions", failing)
    reader = planted.person()
    lead(planted, reader, company="Zanzibar", location="Denver, CO")

    async with client_for(planted.database_url) as client:
        with pytest.raises(DBAPIError) as failure:  # nothing catches it, so it is logged
            await client.post(
                "/leads/search",
                json={"company": "Zanzibar", "place": "Denver"},
                headers=reader.headers,
            )

    assert "DivisionByZero" in str(failure.value)
    assert "Zanzibar" not in str(failure.value)
    assert "Denver" not in str(failure.value)


async def test_finds_what_was_published_in_the_last_days_and_nothing_undated(
    planted: Planted,
) -> None:
    reader = planted.person()
    now = datetime.now(UTC)
    today = lead(planted, reader, published=now - timedelta(hours=1), score=5)
    last_week = lead(planted, reader, published=now - timedelta(days=6), score=4)
    lead(planted, reader, published=now - timedelta(days=8), score=5)
    lead(planted, reader, published=None, seen=now, score=5)

    assert await found(planted, reader, published_within_days=1) == [today]
    assert await found(planted, reader, published_within_days=7) == [today, last_week]


async def test_a_lead_must_pass_every_filter(planted: Planted) -> None:
    reader = planted.person()
    both = lead(planted, reader, company="Example Lamps", workplace="remote")
    lead(planted, reader, company="Example Lamps", workplace="on-site")
    lead(planted, reader, company="Example Oil", workplace="remote")

    assert await found(planted, reader, company="lamps", workplaces=["remote"]) == [both]


async def test_orders_by_the_newest_or_the_highest_pay_with_the_unknown_last(
    planted: Planted,
) -> None:
    reader = planted.person()
    best = planted.posting(title="Keeper", published=START)
    planted.score(reader, best, score=5, posted_pay_low=90_000)
    newest = planted.posting(title="Pilot", published=LATER)
    planted.score(reader, newest, score=2, posted_pay_low=50_000, posted_pay_high=120_000)
    undated = planted.posting(title="Signaller", published=None, seen=LATER)
    planted.score(reader, undated, score=4)

    assert await found(planted, reader) == [best, undated, newest]
    assert await found(planted, reader, sort="newest") == [newest, best, undated]
    assert await found(planted, reader, sort="pay") == [newest, best, undated]


async def test_leads_of_one_pay_are_ordered_by_rank(planted: Planted) -> None:
    reader = planted.person()
    # The one seen last, and so the newest, is the one that fits worse.
    high, low = planted.posting(title="Pilot"), planted.posting(title="Keeper")
    planted.score(reader, high, score=5, posted_pay_high=80_000)
    planted.score(reader, low, score=2, posted_pay_high=80_000)
    unpaid = lead(planted, reader, score=4)

    assert await found(planted, reader, sort="pay") == [high, low, unpaid]


async def test_keeps_a_companys_leads_together_by_its_first(planted: Planted) -> None:
    reader = planted.person()
    lamps_second = lead(planted, reader, company="Lamps", score=2, published=LATER)
    oil = lead(planted, reader, company="Oil", score=4, published=START)
    lamps_first = lead(planted, reader, company="Lamps", score=5, published=START)
    ropes = lead(planted, reader, company="Ropes", score=3, published=START - timedelta(days=1))

    assert await found(planted, reader) == [lamps_first, oil, ropes, lamps_second]
    together = [lamps_first, lamps_second, oil, ropes]
    assert await found(planted, reader, by_company=True) == together
    # The companies stand in the order asked for, not always by the best.
    newest = [lamps_second, lamps_first, oil, ropes]
    assert await found(planted, reader, by_company=True, sort="newest") == newest


async def test_starred_leads_stand_first_in_every_order_and_in_that_order_among_themselves(
    planted: Planted,
) -> None:
    reader = planted.person()

    def rated(title: str, published: datetime, score: int, pay: int) -> int:
        posting_id = planted.posting(title=title, published=published)
        planted.score(reader, posting_id, score=score, posted_pay_high=pay)
        return posting_id

    # The dates here earn next to no newness, so the rating decides the rank.
    one = rated("Keeper", START, 5, 90_000)
    two = rated("Pilot", LATER, 4, 120_000)
    older = rated("Signaller", START - timedelta(days=9), 3, 60_000)
    oldest = rated("Cook", START - timedelta(days=10), 2, 70_000)
    star(planted, reader, older, oldest)

    assert await found(planted, reader) == [older, oldest, one, two]
    assert await found(planted, reader, sort="newest") == [older, oldest, two, one]
    assert await found(planted, reader, sort="pay") == [oldest, older, two, one]
    leads = (await search(planted, reader))["leads"]
    assert [one["starred"] for one in leads] == [True, True, False, False]


async def test_a_company_with_a_starred_lead_stands_first(planted: Planted) -> None:
    reader = planted.person()
    oil = lead(planted, reader, company="Oil", score=5)
    lamps = lead(planted, reader, company="Lamps", score=4)
    lamps_starred = lead(planted, reader, company="Lamps", score=2)
    star(planted, reader, lamps_starred)

    assert await found(planted, reader) == [lamps_starred, oil, lamps]
    assert await found(planted, reader, by_company=True) == [lamps_starred, lamps, oil]


async def test_a_starred_lead_must_pass_the_filters_too(planted: Planted) -> None:
    reader = planted.person()
    remote = lead(planted, reader, workplace="remote")
    on_site = lead(planted, reader, workplace="on-site")
    star(planted, reader, on_site)

    assert await found(planted, reader, workplaces=["remote"]) == [remote]


async def test_another_persons_star_moves_nothing(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    best = lead(planted, reader, score=5)
    starred = lead(planted, reader, score=1)
    planted.score(other, starred)
    star(planted, other, starred)

    leads = (await search(planted, reader))["leads"]
    assert [(one["posting_id"], one["starred"]) for one in leads] == [
        (best, False),
        (starred, False),
    ]


async def test_a_company_in_other_capitals_is_a_group_of_its_own(planted: Planted) -> None:
    # As it is to the page, which reads its groups off the names.
    reader = planted.person()
    first = lead(planted, reader, company="Lamps", score=5)
    capitals = lead(planted, reader, company="LAMPS", score=4)
    second = lead(planted, reader, company="Lamps", score=3)

    assert await found(planted, reader, by_company=True) == [first, second, capitals]


async def test_reaches_every_lead_a_page_at_a_time(planted: Planted) -> None:
    reader = planted.person()
    for number in range(103):
        lead(planted, reader, company="Oil" if number % 2 else "Lamps")
    other = planted.person()
    lead(planted, other)
    # Last of them all without its star: the lowest rated.
    starred = lead(planted, reader, company="Lamps", score=1)
    star(planted, reader, starred)
    everyone = {*planted.postings[:103], starred}

    for asked in ({}, {"by_company": True}, {"sort": "newest"}):
        first = await search(planted, reader, **asked)
        second = await search(planted, reader, offset=100, **asked)
        past = await search(planted, reader, offset=104, **asked)

        assert [len(page["leads"]) for page in (first, second, past)] == [100, 4, 0]
        assert [page["total"] for page in (first, second, past)] == [104, 104, 104]
        assert first["leads"][0]["posting_id"] == starred
        ids = {one["posting_id"] for page in (first, second) for one in page["leads"]}
        assert ids == everyone

    # The group at the end of the first page goes on at the start of the next.
    by_company = (await search(planted, reader, by_company=True))["leads"]
    assert len(list(groupby(one["company"] for one in by_company))) == 2


@pytest.mark.parametrize(
    "asked",
    [
        {"offset": -1},
        {"offset": 2**63},
        {"workplaces": ["moonbase"]},
        {"place": "  "},
        {"place": "a" * 101},
        {"company": ""},
        {"company": "a\u0000b"},
        {"published_within_days": 0},
        {"published_within_days": 366},
        {"sort": "moonbase"},
        {"stack": "moonbase"},
    ],
)
async def test_refuses_what_it_cannot_ask_for_and_quotes_none_of_it(
    planted: Planted, asked: dict[str, Any]
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        response = await client.post("/leads/search", json=asked, headers=reader.headers)

    assert response.status_code == 422
    assert "moonbase" not in response.text
