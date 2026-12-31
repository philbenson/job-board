"""The requests that read the jobs a person added: the list of them, and one as it was said."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import httpx
import pytest
from planted_leads import START, Planted, Reader, client_for

from job_board.own_jobs.routes import MAX_OWN_JOBS
from job_board.web.recognized_refusals import NO_SUCH_LEAD

A_JOB = {"title": "Harbour Engineer", "company": "Quillfeather"}
EVERY_DETAIL = {
    **A_JOB,
    "location": "Lisbon",
    "workplace": "hybrid",
    "url": "https://careers.example.com/jobs/harbour-engineer?ref=a%20b#apply",
    "description": "Keep the harbour lit.",
    "pay_summary": "$150,000 to $180,000 a year",
}
NO_DETAIL = {**dict.fromkeys(EVERY_DETAIL), **A_JOB}
# What a model answered when it was asked to rate a job, by how that went.
ANSWERS: dict[str, dict[str, Any]] = {
    "scored": {"score": 4, "fit": 80},
    "unreadable": {"outcome": "unreadable", "score": None, "reason": None},
}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def added(client: httpx.AsyncClient, reader: Reader, **said: Any) -> int:
    answer = await client.post("/own-jobs", json={**A_JOB, **said}, headers=reader.headers)
    assert answer.status_code == 201, answer.text
    posting: int = answer.json()["posting_id"]
    return posting


async def page(client: httpx.AsyncClient, reader: Reader, **asked: int) -> dict[str, Any]:
    answer = await client.get("/own-jobs", params=asked, headers=reader.headers)
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


async def the_one(planted: Planted, reader: Reader) -> dict[str, Any]:
    """The one job of the reader's, as the list has it."""
    async with client_for(planted.database_url) as client:
        (job,) = (await page(client, reader))["jobs"]
    assert isinstance(job, dict)
    return job


async def as_said(client: httpx.AsyncClient, reader: Reader, posting: int) -> dict[str, Any]:
    answer = await client.get(f"/own-jobs/{posting}", headers=reader.headers)
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def noon(day: str) -> str:
    return datetime.combine(date.fromisoformat(day), time(12), UTC).isoformat()[:19] + "Z"


async def test_the_list_shows_what_was_said_of_a_job_without_its_text(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(
            client, reader, **EVERY_DETAIL, found_on="2026-10-03", closed_on="2026-10-20"
        )
    assert await the_one(planted, reader) == {
        "posting_id": posting,
        **A_JOB,
        "location": "Lisbon",
        "url": EVERY_DETAIL["url"],
        "found_at": noon("2026-10-03"),
        "closed_at": noon("2026-10-20"),
        "scoring": "not_yet",
        "score": None,
        "fit": None,
        "marked": None,
        "on_a_board": False,
    }


async def test_the_list_is_the_newest_found_first_and_only_the_persons_own(
    planted: Planted,
) -> None:
    reader, other = planted.person(), planted.person()
    planted.posting()
    planted.posting(owner=other, title="Pilot")
    days = {"Older": 1, "Newest": 3, "Same day, added first": 2, "Same day, added second": 2}
    for title, day in days.items():
        planted.posting(owner=reader, title=title, seen=START + timedelta(days=day))
    async with client_for(planted.database_url) as client:
        found = await page(client, reader)
        nobodys = await page(client, planted.person())
    titles = [job["title"] for job in found["jobs"]]
    assert titles == ["Newest", "Same day, added second", "Same day, added first", "Older"]
    assert found["total"] == 4
    assert nobodys == {"jobs": [], "total": 0}


async def test_the_list_comes_in_pages(planted: Planted) -> None:
    reader = planted.person()
    for number in range(MAX_OWN_JOBS + 1):
        planted.posting(owner=reader, title=f"Engineer {number}")
    async with client_for(planted.database_url) as client:
        first = await page(client, reader)
        second = await page(client, reader, offset=MAX_OWN_JOBS)
        past_the_end = await page(client, reader, offset=MAX_OWN_JOBS + 1)
    assert [len(one["jobs"]) for one in (first, second, past_the_end)] == [MAX_OWN_JOBS, 1, 0]
    ids = [job["posting_id"] for one in (first, second) for job in one["jobs"]]
    assert ids == sorted(ids, reverse=True)
    assert len({*ids}) == MAX_OWN_JOBS + 1
    assert {one["total"] for one in (first, second, past_the_end)} == {MAX_OWN_JOBS + 1}


@pytest.mark.parametrize(
    ("content", "outcome", "scoring"),
    [
        (None, None, "no_text"),
        ("Tides", None, "not_yet"),
        ("Tides", "scored", "scored"),
        ("Tides", "unreadable", "unreadable"),
        # A text taken away since: what became of the rating is still said.
        (None, "scored", "scored"),
        (None, "unreadable", "unreadable"),
    ],
)
async def test_the_list_says_how_the_rating_of_a_job_stands(
    planted: Planted, content: str | None, outcome: str | None, scoring: str
) -> None:
    reader = planted.person()
    posting = planted.posting(owner=reader, content=content)
    if outcome is not None:
        planted.score(reader, posting, **ANSWERS[outcome])
    job = await the_one(planted, reader)
    assert (job["scoring"], job["score"], job["fit"]) == (
        scoring,
        *((4, 80) if scoring == "scored" else (None, None)),
    )


async def test_a_job_reads_the_rating_and_the_mark_on_a_boards_posting_of_it(
    planted: Planted,
) -> None:
    reader, other = planted.person(), planted.person()
    planted.posting(owner=reader)
    board = planted.posting()
    planted.score(reader, board, score=5, fit=90)
    planted.score(other, board, score=1, fit=10)
    planted.keep(reader, board, {})
    job = await the_one(planted, reader)
    assert (job["scoring"], job["score"], job["fit"]) == ("scored", 5, 90)
    assert (job["marked"], job["on_a_board"]) == ("applied", True)


async def test_no_word_of_another_person_reaches_the_list(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    mine = planted.posting(owner=reader, content=None)
    # Which only a fault could put there.
    planted.score(other, mine, **ANSWERS["unreadable"])
    theirs = planted.posting(owner=other)
    planted.score(other, theirs)
    planted.keep(other, theirs, {})
    # On a board that only the other person linked.
    linked = planted.posting(board="only-linked", named=False)
    planted.link(other, linked)
    job = await the_one(planted, reader)
    assert (job["scoring"], job["marked"], job["on_a_board"]) == ("no_text", None, False)


@pytest.mark.parametrize(
    ("closed_days_after", "on_a_board"),
    [(1, True), (-1, False)],
    ids=["closed since the day it was found", "closed before that"],
)
async def test_a_board_has_the_job_only_if_it_listed_it_since_it_was_found(
    planted: Planted, closed_days_after: int, on_a_board: bool
) -> None:
    reader = planted.person()
    planted.posting(owner=reader, seen=START)
    board = planted.posting(seen=START - timedelta(days=30))
    planted.change(board, closed_at=START + timedelta(days=closed_days_after))
    assert (await the_one(planted, reader))["on_a_board"] is on_a_board


async def test_a_job_is_read_as_it_was_said(planted: Planted) -> None:
    reader = planted.person()
    days = {"found_on": "2026-10-03", "published_on": "2026-10-01", "closed_on": "2026-10-20"}
    async with client_for(planted.database_url) as client:
        whole = await added(client, reader, **EVERY_DETAIL, **days)
        bare = await added(client, reader, title="Pilot", found_on="2026-10-03")
        answers = [await as_said(client, reader, posting) for posting in (whole, bare)]
    found = {"found_at": noon("2026-10-03"), "rated": False}
    assert answers == [
        {
            "posting_id": whole,
            **EVERY_DETAIL,
            **found,
            "published_at": noon("2026-10-01"),
            "closed_at": noon("2026-10-20"),
        },
        {
            "posting_id": bare,
            **NO_DETAIL,
            "title": "Pilot",
            **found,
            "published_at": None,
            "closed_at": None,
        },
    ]


AWKWARD = {
    "angle brackets": "if a < b and c > d, <b>bold</b> stays as typed",
    "ampersands": "Fish & chips; R&D &",
    "entities typed": "&lt;b&gt; and &amp;lt; and &amp; and &nbsp; and &#39; and &copy",
    "blank lines": "One\n\n\nFour",
    "a line that is a break": "One\n<br>\nThree<br>and<br/>more <BR>",
    "a break as it is kept": "One\n&lt;br&gt;\nThree",
    "carriage returns": "One\r\nTwo\r\n\r\nFour",
    "spaces and tabs": "One\n\t  two   three",
    "quotation marks": "'single' and \"double\"",
}


@pytest.mark.parametrize("pasted", AWKWARD.values(), ids=AWKWARD)
async def test_a_text_comes_back_as_it_was_pasted(planted: Planted, pasted: str) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, description=pasted)
        once = (await as_said(client, reader, posting))["description"]
        answer = await client.patch(
            f"/own-jobs/{posting}", json={"description": once}, headers=reader.headers
        )
        assert answer.status_code == 200
        twice = (await as_said(client, reader, posting))["description"]
    # Every line break is one character, however the text was pasted.
    assert once == pasted.replace("\r\n", "\n")
    assert twice == once


@pytest.mark.parametrize("outcome", ANSWERS)
async def test_a_job_says_whether_it_will_not_be_rated_again(
    planted: Planted, outcome: str
) -> None:
    reader = planted.person()
    asked, copied = planted.posting(owner=reader, title="Pilot"), planted.posting(owner=reader)
    planted.score(reader, asked, **ANSWERS[outcome])
    planted.score(planted.person(), copied)  # which only a fault could put there
    # The rating of a board's posting is not one of the job itself.
    planted.score(reader, planted.posting())
    async with client_for(planted.database_url) as client:
        said = [await as_said(client, reader, posting) for posting in (asked, copied)]
    assert [one["rated"] for one in said] == [True, False]


async def test_no_other_posting_can_be_read_as_ones_own(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    rated = planted.posting()
    planted.score(reader, rated)
    theirs = planted.posting(owner=other)
    async with client_for(planted.database_url) as client:
        answers = [
            await client.get(f"/own-jobs/{posting}", headers=reader.headers)
            for posting in (rated, theirs, 2**62)
        ]
    assert [(answer.status_code, answer.json()) for answer in answers] == [
        (404, {"detail": NO_SUCH_LEAD})
    ] * 3
