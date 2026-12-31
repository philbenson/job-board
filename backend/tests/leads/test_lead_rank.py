"""The rank of a lead, each case worked by hand and run through the query.

The rank is read back as the statement computes it, before it is rounded for showing. Weights of 1
and 0 single out one part. Every amount, city and company here is invented.
"""

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from search_examples import CITIES, COMPANIES
from sqlalchemy import Connection, insert, select, text

from job_board.leads.rank import PlacesRead, lead_rank, places_read
from job_board.leads.weights import DEFAULT_WEIGHTS, LeadWeights
from job_board.models import JobNotes, Posting, Score
from job_board.profiles.sections import Office, Pay, Places

NOW = datetime(2026, 9, 1, 12, tzinfo=UTC)

FIT = LeadWeights(fit=1, newness=0, pay=0, place=0)
NEWNESS = LeadWeights(fit=0, newness=1, pay=0, place=0)
PAY = LeadWeights(fit=0, newness=0, pay=1, place=0)
PLACE = LeadWeights(fit=0, newness=0, pay=0, place=1)


@dataclass(frozen=True)
class Posted:
    """What a case says of a posting and its rating, the rest unremarkable.

    With no ``score`` there is no rating, and nothing that only a rating would say.
    """

    score: int | None = 3
    fit: int | None = 50
    published: datetime | None = NOW
    pay: tuple[int | None, int | None] = (None, None)
    workplace: str | None = None  # as the rating says
    source_workplace: str | None = None  # as the job board says
    office_days: int | None = None
    location: str | None = "Fairview, OH"
    company: str | None = "Example Co"
    board: str = "example-board"
    noted: dict[str, int] = field(default_factory=dict)  # what the person keeps beside it


@dataclass(frozen=True)
class Asker:
    pay: Pay | None = None
    places: Places | None = None
    weights: LeadWeights = field(default_factory=lambda: DEFAULT_WEIGHTS)


def read(posted: Posted, places: Places | None) -> PlacesRead | None:
    """As the route reads the answer about places, against this one posting."""
    if places is None:
        return None
    locations = [posted.location] if posted.location is not None else []
    return places_read(places, locations, [posted.company or posted.board])


def rank_of(connection: Connection, posted: Posted, asker: Asker) -> Decimal:
    person_id = connection.execute(
        text("INSERT INTO people (clerk_user_id) VALUES ('user_ranked') RETURNING id")
    ).scalar_one()
    posting_id = connection.execute(
        text(
            "INSERT INTO postings (source, board, external_id, title, company_name, location, "
            "url, content_html, workplace, first_published_at, source_updated_at, first_seen_at, "
            "last_seen_at) VALUES ('greenhouse', :board, '1', 'Staff Engineer', :company, "
            ":location, 'https://boards.example.com/jobs/1', '<p>Build.</p>', :workplace, "
            ":published, :now, :now, :now) RETURNING id"
        ),
        {
            "board": posted.board,
            "company": posted.company,
            "location": posted.location,
            "workplace": posted.source_workplace,
            "published": posted.published,
            "now": NOW,
        },
    ).scalar_one()
    low, high = posted.pay
    connection.execute(
        text(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model, fit, "
            "posted_pay_low, posted_pay_high, workplace, office_days) SELECT :person, :posting, "
            "'scored', CAST(:score AS int), 'A fair match.', 'a-model', :fit, :low, :high, "
            ":workplace, :days WHERE CAST(:score AS int) IS NOT NULL"
        ),
        {
            "person": person_id,
            "posting": posting_id,
            "score": posted.score,
            "fit": posted.fit,
            "low": low,
            "high": high,
            "workplace": posted.workplace,
            "days": posted.office_days,
        },
    )
    if posted.noted:
        connection.execute(
            insert(JobNotes).values(person_id=person_id, posting_id=posting_id, **posted.noted)
        )
    answered = read(posted, asker.places)
    rank = lead_rank(asker.weights, pay=asker.pay, places=answered, now=NOW)
    found: Decimal = connection.execute(
        select(rank)
        .select_from(Posting)
        .outerjoin(Score, Score.posting_id == Posting.id)
        .outerjoin(JobNotes, JobNotes.posting_id == Posting.id)
    ).scalar_one()
    return found


@pytest.mark.parametrize(
    ("score", "fit", "rank"),
    [
        (3, 0, "0"),
        (3, 72, "72"),
        (3, 100, "100"),
        # A rating with no fit: its score stands in.
        (1, None, "0"),
        (2, None, "25"),
        (3, None, "50"),
        (4, None, "75"),
        (5, None, "100"),
    ],
)
def test_fit_is_the_fit_or_else_the_old_score(
    connection: Connection, score: int, fit: int | None, rank: str
) -> None:
    posted = Posted(score=score, fit=fit)

    assert rank_of(connection, posted, Asker(weights=FIT)) == Decimal(rank)


@pytest.mark.parametrize(
    ("published", "rank"),
    [
        (NOW, "100"),
        (NOW - timedelta(hours=23, minutes=59), "100"),  # still its first day
        (NOW - timedelta(days=14), "50"),
        (NOW - timedelta(days=28), "25"),
        (NOW - timedelta(days=42), "12.5"),
        (NOW - timedelta(days=7), "70.71"),  # the square root of a half
        (NOW + timedelta(days=30), "100"),  # a date in the future earns nothing extra
        (datetime(1970, 1, 1, tzinfo=UTC), "0"),
        (None, "35"),
    ],
)
def test_newness_halves_every_14_days(
    connection: Connection, published: datetime | None, rank: str
) -> None:
    found = rank_of(connection, Posted(published=published), Asker(weights=NEWNESS))

    assert round(found, 2) == Decimal(rank)


A_RANGE = Pay(floor_usd=100_000, ask_usd=140_000)


@pytest.mark.parametrize(
    ("posted", "wanted", "rank"),
    [
        ((90_000, 150_000), A_RANGE, "100"),  # the top decides, not the bottom
        ((90_000, 140_000), A_RANGE, "100"),
        ((90_000, 139_999), A_RANGE, "50"),
        ((90_000, 100_001), A_RANGE, "50"),
        ((90_000, 100_000), A_RANGE, "0"),
        ((60_000, 80_000), A_RANGE, "0"),
        ((150_000, None), A_RANGE, "100"),  # one figure stands for the range
        ((None, 120_000), A_RANGE, "50"),
        ((None, None), A_RANGE, "40"),
        ((90_000, 150_000), None, "40"),
        # The ask is checked first, so a floor equal to it still earns full marks.
        ((None, 120_000), Pay(floor_usd=120_000, ask_usd=120_000), "100"),
        ((None, 119_999), Pay(floor_usd=120_000, ask_usd=120_000), "0"),
        ((None, 1), Pay(floor_usd=0, ask_usd=0), "100"),
    ],
)
def test_pay_is_the_top_of_the_posted_range_against_the_floor_and_the_ask(
    connection: Connection, posted: tuple[int | None, int | None], wanted: Pay | None, rank: str
) -> None:
    assert rank_of(connection, Posted(pay=posted), Asker(pay=wanted, weights=PAY)) == Decimal(rank)


def places(
    *cities: str, remote_ok: bool = True, moving: bool = False, moving_for: tuple[str, ...] = ()
) -> Places:
    return Places(
        remote_ok=remote_ok,
        offices=[Office(city=city, days_a_week=3) for city in cities],
        states=[],
        will_relocate=moving,
        relocate_for=list(moving_for),
    )


@pytest.mark.parametrize(
    ("workplace", "days", "wanted", "rank"),
    [
        ("remote", None, places(), "100"),
        ("remote", None, places(remote_ok=False), "50"),
        ("remote", None, None, "50"),
        (None, None, places("Fairview"), "50"),
        (None, 2, places("Fairview"), "50"),
        ("hybrid", 2, None, "50"),
        # 0.8 near a named city, less 0.05 a day: the posting's days, or 3 and 5.
        ("hybrid", 1, places("Fairview"), "75"),
        ("hybrid", None, places("Fairview"), "65"),
        ("on-site", 4, places("Fairview"), "60"),
        ("on-site", None, places("Fairview"), "55"),
        ("on-site", None, places("Fairview", moving=True), "55"),
        # 0.4 elsewhere for someone who would move.
        ("hybrid", 2, places("Lakeside", moving=True), "30"),
        ("on-site", None, places(moving=True), "15"),
        ("on-site", None, places("Lakeside", moving_for=("example co",)), "15"),
        # 0.2 elsewhere for someone who would not, and never below nothing.
        ("hybrid", 2, places("Lakeside"), "10"),
        ("hybrid", None, places(moving_for=("Other Co",)), "5"),
        ("on-site", None, places("Lakeside"), "0"),
    ],
)
def test_place_is_the_workplace_the_city_and_the_days_in_the_office(
    connection: Connection,
    workplace: str | None,
    days: int | None,
    wanted: Places | None,
    rank: str,
) -> None:
    posted = Posted(workplace=workplace, office_days=days)

    assert rank_of(connection, posted, Asker(places=wanted, weights=PLACE)) == Decimal(rank)


@pytest.mark.parametrize("location", [None, "", "  \n"])
def test_an_office_whose_place_nobody_stated_gets_the_middle_mark(
    connection: Connection, location: str | None
) -> None:
    posted = Posted(workplace="hybrid", location=location)
    asker = Asker(places=places("Fairview"), weights=PLACE)

    assert rank_of(connection, posted, asker) == 50


@pytest.mark.parametrize("by_its_board", [False, True], ids=["a company", "a board"])
@pytest.mark.parametrize(("listed", "company", "same"), COMPANIES)
def test_a_company_to_move_for_is_known_by_the_table_the_search_is_held_to(
    connection: Connection, listed: str, company: str, same: bool, by_its_board: bool
) -> None:
    named = Posted(company=None, board=company) if by_its_board else Posted(company=company)
    posted = replace(named, workplace="hybrid", office_days=2)
    asker = Asker(places=places(moving_for=(listed,)), weights=PLACE)

    assert rank_of(connection, posted, asker) == (30 if same else 10)


@pytest.mark.parametrize(
    ("source", "rating", "rank"),
    [
        ("remote", None, "100"),
        ("remote", "on-site", "100"),
        ("on-site", "remote", "55"),  # 0.8 less five days
        ("hybrid", "on-site", "65"),  # 0.8 less three
        ("hybrid", None, "65"),
        ("on-site", None, "55"),
        (None, "remote", "100"),
    ],
)
def test_the_job_boards_own_workplace_wins_over_the_ratings(
    connection: Connection, source: str | None, rating: str | None, rank: str
) -> None:
    posted = Posted(source_workplace=source, workplace=rating)
    asker = Asker(places=places("Fairview"), weights=PLACE)

    assert rank_of(connection, posted, asker) == Decimal(rank)


@pytest.mark.parametrize(
    ("location", "city", "named"),
    [
        ("Fairview, OH", "Fairview", True),
        ("Lakeside; Fairview", "fairview", True),
        ("FAIRVIEW/Lakeside", "Fairview", True),
        ("Port  Example, OH", "Port Example", True),
        ("St. Example, OH", "St. Example", True),
        ("Élan-sur-Mer", "Élan-sur-Mer", True),
        ("Fairviewtown, OH", "Fairview", False),
        ("New Fairview1", "Fairview", False),
        # The city is text, never a pattern.
        ("Stx Example", "St. Example", False),
        ("Lakeside", ".*", False),
        ("Lakeside", "Fairview|Lakeside", True),  # as two cities typed in one answer
        ("Lakeside", "%", False),
        ("Lakeside", "(", False),
        ("Lakeside", "\\w+", False),
        ("Lakeside (East)", "(East)", True),
        # What is missed by judging a town the list lacks by its name, kept here so that a change
        # shows itself.
        ("New Fairview, OH", "Fairview", True),  # another city, counted as near
        ("Fairvw, OH", "Fairview", False),  # the same city, spelled short
    ],
)
def test_a_town_the_list_lacks_is_matched_by_its_whole_name_as_plain_text(
    connection: Connection, location: str, city: str, named: bool
) -> None:
    posted = Posted(workplace="hybrid", office_days=2, location=location)
    asker = Asker(places=places(city), weights=PLACE)

    assert rank_of(connection, posted, asker) == (70 if named else 10)


@pytest.mark.parametrize(
    ("typed", "location", "near"),
    [
        (city.typed, location, location in city.near)
        for city in CITIES
        for location in (*city.near, *city.untold, *city.elsewhere)
    ],
)
def test_an_office_is_near_by_the_table_the_search_is_held_to(
    connection: Connection, typed: str, location: str, near: bool
) -> None:
    posted = Posted(workplace="hybrid", office_days=2, location=location)
    asker = Asker(places=places(typed), weights=PLACE)

    assert rank_of(connection, posted, asker) == (70 if near else 10)


def test_any_one_of_the_persons_cities_is_enough(connection: Connection) -> None:
    posted = Posted(workplace="hybrid", office_days=2, location="Lakeside, OH")
    asker = Asker(places=places("Fairview", "Lakeside"), weights=PLACE)

    assert rank_of(connection, posted, asker) == 70


WANTED = Asker(pay=A_RANGE, places=places("Fairview"))
FULL_MARKS = Posted(fit=100, pay=(None, 150_000), workplace="remote")


@pytest.mark.parametrize(
    ("posted", "asker", "rank"),
    [
        (FULL_MARKS, WANTED, "100"),
        # 35 x 0.8 + 25 x 0.5 + 15 x 0.5 + 15 x 0.65 = 57.75, over 90.
        (
            Posted(
                fit=80,
                published=NOW - timedelta(days=14),
                pay=(90_000, 120_000),
                workplace="hybrid",
            ),
            WANTED,
            "64.17",
        ),
        # A rating of 4 with no fit, undated, by someone who answered nothing:
        # 35 x 0.75 + 25 x 0.35 + 15 x 0.4 + 15 x 0.5 = 48.5, over 90.
        (Posted(score=4, fit=None, published=None), Asker(), "53.89"),
        # 10 x 0.8 + 0 + 30 x 0.4 + 0 = 20, over 40.
        (
            Posted(fit=80),
            Asker(weights=LeadWeights(fit=10, newness=0, pay=30, place=0)),
            "50",
        ),
    ],
)
def test_the_rank_is_the_weighted_share_of_the_four_marks(
    connection: Connection, posted: Posted, asker: Asker, rank: str
) -> None:
    assert round(rank_of(connection, posted, asker), 2) == Decimal(rank)


@pytest.mark.parametrize("weight", [1, 37, 100])
def test_full_marks_give_100_whatever_the_weights_add_to(
    connection: Connection, weight: int
) -> None:
    weights = LeadWeights(fit=weight, newness=weight, pay=weight, place=weight)

    assert rank_of(connection, FULL_MARKS, Asker(WANTED.pay, WANTED.places, weights)) == 100


@pytest.mark.parametrize(
    "fit",
    [
        0,
        85,  # the two numbers disagree, and the score decides
        None,
    ],
)
def test_a_job_rated_1_ranks_0_whatever_else_it_has(
    connection: Connection, fit: int | None
) -> None:
    posted = Posted(score=1, fit=fit, pay=(None, 150_000), workplace="remote")

    assert rank_of(connection, posted, WANTED) == 0


def test_a_job_rated_2_is_ranked_by_its_parts(connection: Connection) -> None:
    # 35 x 0 + 25 + 15 + 15 = 55, over 90.
    posted = Posted(score=2, fit=0, pay=(None, 150_000), workplace="remote")

    assert round(rank_of(connection, posted, WANTED), 2) == Decimal("61.11")


@pytest.mark.parametrize(
    ("asker", "rank"),
    [
        (Asker(weights=FIT), 50),
        (Asker(weights=NEWNESS), 100),
        (Asker(weights=PAY, pay=A_RANGE), 40),
        (Asker(weights=PLACE, places=places()), 100),
    ],
    ids=["fit", "newness", "pay", "place"],
)
def test_a_job_with_no_rating_gets_what_its_posting_says_and_the_middle_mark_for_the_rest(
    connection: Connection, asker: Asker, rank: int
) -> None:
    unrated = Posted(score=None, source_workplace="remote")

    assert rank_of(connection, unrated, asker) == rank


@pytest.mark.parametrize(
    ("own_fit", "rank"), [(1, "0"), (2, "25"), (3, "50"), (4, "75"), (5, "100")]
)
def test_the_persons_own_fit_counts_as_a_score_does_until_there_is_a_rating(
    connection: Connection, own_fit: int, rank: str
) -> None:
    unrated = Posted(score=None, noted={"own_fit": own_fit})

    assert rank_of(connection, unrated, Asker(weights=FIT)) == Decimal(rank)


def test_a_job_that_the_person_gives_the_lowest_fit_ranks_nothing(connection: Connection) -> None:
    beside_todays_date = Posted(score=None, noted={"own_fit": 1})

    assert rank_of(connection, beside_todays_date, Asker(weights=NEWNESS)) == 0


@pytest.mark.parametrize(
    ("rating", "own_fit", "rank"),
    [
        ({"score": 4, "fit": 72}, 1, "72"),
        ({"score": 4, "fit": None}, 1, "75"),
        ({"score": 1, "fit": 40}, 5, "0"),
    ],
    ids=["a fit", "a score alone", "a score of 1"],
)
def test_a_rating_goes_before_the_persons_own_fit(
    connection: Connection, rating: dict[str, int | None], own_fit: int, rank: str
) -> None:
    rated = Posted(**rating, noted={"own_fit": own_fit})  # type: ignore[arg-type]

    assert rank_of(connection, rated, Asker(weights=FIT)) == Decimal(rank)


@pytest.mark.parametrize(
    ("stated", "noted", "rank"),
    [
        ((None, None), {"posted_pay_low": 1, "posted_pay_high": 200_000}, 100),
        ((None, None), {"posted_pay_low": 200_000}, 100),
        ((None, None), {"pay_to_ask": 200_000, "pay_asked": 200_000}, 40),
        ((1, None), {"posted_pay_high": 200_000}, 0),
    ],
    ids=["the most noted", "the least noted", "what they would ask", "what the rating read"],
)
def test_the_pay_that_the_person_noted_stands_in_for_one_that_the_rating_did_not_find(
    connection: Connection,
    stated: tuple[int | None, int | None],
    noted: dict[str, int],
    rank: int,
) -> None:
    asker = Asker(weights=PAY, pay=A_RANGE)

    assert rank_of(connection, Posted(pay=stated, noted=noted), asker) == rank


@pytest.mark.parametrize(
    ("read_in_it", "rank"), [(None, 75), (4, 60)], ids=["none read", "what the rating read"]
)
def test_the_office_days_that_the_person_noted_stand_in_for_those_that_the_rating_did_not_find(
    connection: Connection, read_in_it: int | None, rank: int
) -> None:
    hybrid = Posted(source_workplace="hybrid", office_days=read_in_it, noted={"office_days": 1})

    assert rank_of(connection, hybrid, Asker(weights=PLACE, places=places("Fairview"))) == rank


def test_the_persons_cities_travel_beside_the_statement_never_in_it() -> None:
    near = places_read(places("Fairview"), ["Fairview"], [])
    compiled = lead_rank(DEFAULT_WEIGHTS, pay=None, places=near, now=NOW).compile()
    values: dict[str, Any] = dict(compiled.params)

    assert "Fairview" not in str(compiled)
    assert any("Fairview" in str(value) for value in values.values()), json.dumps(
        values, default=str
    )
