"""The routes for what a person did about their leads: applied for the job, or passed on it."""

import asyncio
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import table_rows
from marked_leads import KEPT_LEAD, mark, marks, undo
from planted_leads import LATER, START, Planted, Reader, client_for
from sqlalchemy import make_url, text

from job_board.leads import listing
from job_board.leads.rank import places_read

REFUSED_BODY = b'{"detail":"sign-in required"}'
APPLIED = {"kind": "applied"}
PASSED = {"kind": "passed"}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def leads(client: httpx.AsyncClient, reader: Reader) -> list[int]:
    response = await client.post("/leads/search", json={}, headers=reader.headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == len(body["leads"])
    return [lead["posting_id"] for lead in body["leads"]]


def postings_of(body: dict[str, Any]) -> list[int]:
    return [made["posting_id"] for made in body["marks"]]


@pytest.mark.parametrize(
    "body", [APPLIED, PASSED, {"kind": "passed", "reason": "Too much travel."}]
)
async def test_a_marked_lead_leaves_the_leads_and_is_listed_until_it_is_taken_back(
    planted: Planted, body: dict[str, Any]
) -> None:
    reader = planted.person()
    marked, left = planted.posting(), planted.posting(title="Harbour Engineer")
    planted.score(reader, marked, score=5, reason="Right on target.")
    planted.form(marked, 0, 0)
    planted.score(reader, left)
    other_kind = "passed" if body["kind"] == "applied" else "applied"

    async with client_for(planted.database_url) as client:
        before = (await client.post("/leads/search", json={}, headers=reader.headers)).json()[
            "leads"
        ][0]
        made = await mark(client, reader, marked, body)
        assert made.status_code == 200
        assert await leads(client, reader) == [left]
        listed = await marks(client, reader, body["kind"])
        assert await marks(client, reader, other_kind) == {"marks": [], "total": 0}

        assert (await undo(client, reader, marked)).status_code == 204
        assert await leads(client, reader) == [marked, left]
        assert await marks(client, reader, body["kind"]) == {"marks": [], "total": 0}

    # What the list alone says of a lead, and a kept lead does not.
    assert before.pop("starred") is False
    assert before.pop("quick_apply") is True
    assert before.pop("has_brief") is False
    assert before.pop("has_resume") is False
    assert before.pop("changed_since_rated") is False
    assert before.pop("still_weighing") is None
    assert before.pop("noted") is False
    assert before.pop("keeps_documents") is False
    assert before.pop("closed_at") is None
    assert listed == {"marks": [made.json()], "total": 1}
    assert datetime.fromisoformat(made.json()["marked_at"]) > LATER
    assert made.json() == {
        "posting_id": marked,
        "kind": body["kind"],
        "reason": body.get("reason"),
        "marked_at": made.json()["marked_at"],
        "happened_on": None,
        "still_open": True,
        "has_brief": False,
        "has_resume": False,
        "own_fit": None,
        "still_weighing": None,
        "noted": False,
        "keeps_documents": False,
        "lead": before,
        "updates": [],
    }


async def test_the_lead_is_kept_as_it_stood_after_its_posting_changes_and_closes(
    planted: Planted,
) -> None:
    reader = planted.person()
    posting = planted.posting(title="Harbour Engineer")
    planted.score(reader, posting, score=4)

    async with client_for(planted.database_url) as client:
        made = (await mark(client, reader, posting, APPLIED)).json()
        elsewhere = "https://boards.example.com/jobs/2"
        planted.change(posting, title="Another Title", url=elsewhere, closed_at=LATER)
        [kept] = (await marks(client, reader, "applied"))["marks"]

    assert kept["lead"]["title"] == "Harbour Engineer"
    assert kept == {**made, "still_open": False}


async def test_a_lead_kept_by_an_earlier_version_is_still_read(planted: Planted) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.keep(reader, posting, KEPT_LEAD)

    async with client_for(planted.database_url) as client:
        [kept] = (await marks(client, reader, "applied"))["marks"]

    assert {name: kept["lead"][name] for name in KEPT_LEAD} == KEPT_LEAD
    assert kept["lead"]["own_fit"] is None


async def test_a_lead_kept_by_a_later_version_is_read_without_what_that_one_added(
    planted: Planted,
) -> None:
    reader = planted.person()
    planted.keep(reader, planted.posting(), {**KEPT_LEAD, "not_known_here": "yet"})

    async with client_for(planted.database_url) as client:
        [kept] = (await marks(client, reader, "applied"))["marks"]

    assert kept["lead"] == {**KEPT_LEAD, "own_fit": None}


async def test_taking_back_a_closed_postings_mark_returns_the_job_from_another_board(
    planted: Planted,
) -> None:
    reader = planted.person()
    marked = planted.posting()
    twin = planted.posting(board="example-two", source="lever")
    planted.score(reader, marked)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, marked, APPLIED)
        planted.change(marked, closed_at=LATER)
        [kept] = (await marks(client, reader, "applied"))["marks"]
        assert await leads(client, reader) == []
        await undo(client, reader, marked)

        assert kept["still_open"] is False  # which is said of the posting alone
        assert await leads(client, reader) == [twin]


async def test_a_lead_whose_posting_closed_while_they_were_applying_can_be_marked(
    planted: Planted,
) -> None:
    reader = planted.person()
    posting = planted.posting(closed=True)
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        made = await mark(client, reader, posting, APPLIED)

    assert made.status_code == 200
    assert made.json()["still_open"] is False


async def test_a_lead_read_through_its_twins_rating_can_be_marked(planted: Planted) -> None:
    reader = planted.person()
    rated = planted.posting(closed=True)
    twin = planted.posting(board="example-two", source="lever")
    planted.score(reader, rated, score=5, reason="Right on target.")

    async with client_for(planted.database_url) as client:
        assert await leads(client, reader) == [twin]
        made = await mark(client, reader, twin, PASSED)
        assert await leads(client, reader) == []

    assert made.json()["lead"]["score"] == 5
    assert made.json()["posting_id"] == twin


async def test_only_what_was_rated_for_the_person_can_be_marked(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    unrated, unreadable, others = (planted.posting(title=title) for title in ("A", "B", "C"))
    planted.score(reader, unreadable, score=None, reason=None, outcome="unreadable")
    planted.score(other, others)

    async with client_for(planted.database_url) as client:
        answers = [
            await mark(client, reader, posting, APPLIED)
            for posting in (unrated, unreadable, others, 2**63 - 1)
        ]
        assert await leads(client, other) == [others]

    assert {(answer.status_code, answer.content) for answer in answers} == {
        (404, b'{"detail":"no such lead"}')
    }


@pytest.mark.parametrize("marked", ["their own posting", "a board's, in the same words"])
async def test_a_job_the_person_added_is_kept_with_its_mark_though_it_has_no_rating(
    planted: Planted, marked: str
) -> None:
    reader = planted.person()
    own = planted.posting(owner=reader)
    listed = planted.posting()

    async with client_for(planted.database_url) as client:
        made = await mark(client, reader, own if marked == "their own posting" else listed, APPLIED)
        assert made.status_code == 200
        [kept] = (await marks(client, reader, "applied"))["marks"]

    assert kept == made.json()
    said = {name: kept["lead"][name] for name in ("title", "score", "reason", "scored_at")}
    assert said == {"title": "Staff Engineer", "score": None, "reason": None, "scored_at": None}


@pytest.mark.parametrize("today", [None, "https://jobs.example.com/right"], ids=["none", "another"])
async def test_a_mark_has_the_address_that_a_job_of_the_persons_own_has_today(
    planted: Planted, today: str | None
) -> None:
    reader = planted.person()
    first = "https://jobs.example.com/1?sent-to=somebody"
    own = planted.posting(owner=reader, url=first)

    async with client_for(planted.database_url) as client:
        made = (await mark(client, reader, own, APPLIED)).json()
        corrected = await client.patch(
            f"/own-jobs/{own}", json={"url": today}, headers=reader.headers
        )
        assert corrected.status_code == 200
        [listed] = (await marks(client, reader, "applied"))["marks"]

    assert made["lead"]["url"] == first
    assert listed == {**made, "lead": {**made["lead"], "url": today or ""}}
    [kept] = table_rows.run(
        planted.database_url,
        "SELECT lead ->> 'url' FROM lead_marks WHERE posting_id = :own",
        own=own,
    )
    assert kept == ("",)


async def test_the_place_and_the_company_of_a_job_that_is_not_theirs_are_not_even_read(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[tuple[set[str], set[str]]] = []

    def watched(answer: Any, places: set[str], companies: set[str]) -> Any:
        read.append((places, companies))
        return places_read(answer, places, companies)

    monkeypatch.setattr(listing, "places_read", watched)
    offices = [{"city": "New York", "days_a_week": 3}]
    places = {"remote_ok": True, "offices": offices, "states": []}
    places |= {"will_relocate": False, "relocate_for": []}
    reader, other = planted.person({"places": places}), planted.person()
    theirs = planted.posting(owner=other, location="New York, NY")
    own = planted.posting(owner=reader, location="Boston, MA")

    async with client_for(planted.database_url) as client:
        assert (await mark(client, reader, theirs, APPLIED)).status_code == 404
        assert (await mark(client, reader, own, APPLIED)).status_code == 200

    assert read == [(set(), set()), ({"Boston, MA"}, {"Example Co"})]


async def test_nobody_sees_or_takes_back_anothers_mark_or_loses_a_lead_to_it(
    planted: Planted,
) -> None:
    reader, other = planted.person(), planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    planted.score(other, posting)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, posting, APPLIED)

        assert await marks(client, other, "applied") == {"marks": [], "total": 0}
        assert await leads(client, other) == [posting]
        refused = await undo(client, other, posting)
        assert (refused.status_code, refused.content) == (404, b'{"detail":"no such mark"}')
        assert postings_of(await marks(client, reader, "applied")) == [posting]


async def test_marking_again_answers_the_mark_there_is_and_takes_the_last_reason(
    planted: Planted,
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        first = (await mark(client, reader, posting, {"kind": "passed", "reason": "Far."})).json()
        again = await mark(client, reader, posting, {"kind": "passed", "reason": "Too far."})
        bare = await mark(client, reader, posting, PASSED)

    assert again.json() == {**first, "reason": "Too far."}
    assert bare.json() == again.json()  # a pass that gives no reason takes none away


@pytest.mark.parametrize("kind", ["applied", "passed"])
async def test_marking_again_takes_the_last_day_given(planted: Planted, kind: str) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        first = (await mark(client, reader, posting, {"kind": kind})).json()
        dated = await mark(client, reader, posting, {"kind": kind, "happened_on": "2026-09-03"})
        again = await mark(client, reader, posting, {"kind": kind, "happened_on": "2026-09-01"})
        bare = await mark(client, reader, posting, {"kind": kind})

    assert dated.json() == {**first, "happened_on": "2026-09-03"}
    assert again.json() == {**first, "happened_on": "2026-09-01"}
    assert bare.json() == again.json()  # a mark that gives no day takes none away


async def test_a_job_already_marked_on_another_board_is_marked_once(planted: Planted) -> None:
    reader = planted.person()
    one = planted.posting()
    two = planted.posting(board="example-two", source="lever")
    planted.score(reader, one)
    planted.score(reader, two)

    async with client_for(planted.database_url) as client:
        first = await mark(client, reader, one, APPLIED)
        second = await mark(client, reader, two, APPLIED)
        listed = await marks(client, reader, "applied")

    assert second.json() == first.json()
    assert postings_of(listed) == [one]


# A known limit, written in job_board.postings.duplicates: a job is matched by the words its
# postings have today, so an edit on one board parts the two.
@pytest.mark.parametrize("edited", ["the marked posting", "its copy"])
async def test_a_marked_job_is_a_lead_again_once_one_board_alone_rewords_it(
    planted: Planted, edited: str
) -> None:
    reader = planted.person()
    marked = planted.posting()
    copy = planted.posting(board="example-two", source="lever")
    planted.score(reader, marked)
    planted.score(reader, copy)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, marked, APPLIED)
        assert await leads(client, reader) == []

        planted.change(marked if edited == "the marked posting" else copy, title="Principal")
        assert await leads(client, reader) == [copy]
        assert postings_of(await marks(client, reader, "applied")) == [marked]

        planted.change(marked, title="Principal")
        planted.change(copy, title="Principal")
        assert await leads(client, reader) == []


@pytest.mark.parametrize(
    ("first", "second", "detail"),
    [
        (
            APPLIED,
            PASSED,
            "You already marked this job as applied. Undo that first to pass on it.",
        ),
        (
            PASSED,
            APPLIED,
            "You already passed on this job. Undo that first to mark it as applied.",
        ),
    ],
)
async def test_the_other_mark_on_a_marked_job_is_refused_and_changes_nothing(
    planted: Planted, first: dict[str, str], second: dict[str, str], detail: str
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        made = (await mark(client, reader, posting, first)).json()
        refused = await mark(client, reader, posting, second)
        listed = await marks(client, reader, first["kind"])

    assert refused.status_code == 409
    assert refused.json() == {"detail": detail, "marked": first["kind"]}
    assert listed == {"marks": [made], "total": 1}


async def test_one_jobs_marks_made_at_once_on_two_boards_leave_one(planted: Planted) -> None:
    reader = planted.person()
    one = planted.posting()
    two = planted.posting(board="example-two", source="lever")
    planted.score(reader, one)
    planted.score(reader, two)

    async with client_for(planted.database_url) as client:
        answers = await asyncio.gather(
            *(mark(client, reader, posting, APPLIED) for posting in (one, two) * 4)
        )
        listed = await marks(client, reader, "applied")

    assert [answer.status_code for answer in answers] == [200] * 8
    assert listed["total"] == 1
    assert {answer.json()["posting_id"] for answer in answers} == set(postings_of(listed))


async def test_taking_a_mark_back_waits_for_a_mark_the_person_is_making(planted: Planted) -> None:
    """Without the wait, the second would find the mark and then nothing to change."""
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, posting, PASSED)
        with planted.engine.begin() as marking:
            marking.execute(
                text("SELECT 1 FROM people WHERE id = :id FOR NO KEY UPDATE"), {"id": reader.id}
            )
            undoing = asyncio.create_task(undo(client, reader, posting))
            finished, _ = await asyncio.wait({undoing}, timeout=0.5)
            assert not finished
        assert (await undoing).status_code == 204


async def test_marks_are_listed_newest_first_a_page_at_a_time(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("job_board.marks.routes.MAX_MARKS", 2)
    reader = planted.person()
    postings = [planted.posting(title=f"Engineer {number}") for number in range(3)]
    for posting in postings:
        planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        for posting in postings:
            await mark(client, reader, posting, APPLIED)
        first = await marks(client, reader, "applied")
        second = await marks(client, reader, "applied", offset=2)
        past = await marks(client, reader, "applied", offset=9)

    assert (postings_of(first), first["total"]) == ([postings[2], postings[1]], 3)
    assert (postings_of(second), second["total"]) == ([postings[0]], 3)
    assert (postings_of(past), past["total"]) == ([], 3)


@pytest.mark.parametrize("kind", ["applied", "passed"])
async def test_a_mark_is_listed_by_the_day_it_happened_where_they_gave_one(
    planted: Planted, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    monkeypatch.setattr("job_board.marks.routes.MAX_MARKS", 2)
    reader = planted.person()
    now = datetime.now(UTC)
    days = [None, *((now - timedelta(days=ago)).date().isoformat() for ago in (9, 2, 9))]
    postings = [planted.posting(title=f"Engineer {number}") for number in range(4)]
    for posting in postings:
        planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        made = []
        for posting, day in zip(postings, days, strict=True):
            body = {"kind": kind} if day is None else {"kind": kind, "happened_on": day}
            answer = await mark(client, reader, posting, body)
            assert answer.status_code == 200
            made.append(answer.json())
        pages = [await marks(client, reader, kind, offset=offset) for offset in (0, 2)]
        # An undo still names the mark by the moment of the click.
        undone = await undo(client, reader, postings[1], made[1]["marked_at"])

    assert [one["happened_on"] for one in made] == days
    assert all(datetime.fromisoformat(one["marked_at"]) > LATER for one in made)
    clicked, nine_days, two_days, nine_days_again = made
    assert pages == [
        {"marks": [clicked, two_days], "total": 4},
        {"marks": [nine_days_again, nine_days], "total": 4},
    ]
    assert undone.status_code == 204


async def test_a_job_marked_where_a_day_had_begun_comes_before_one_of_the_day_before(
    planted: Planted,
) -> None:
    reader = planted.person()
    clicked, dated = planted.posting(title="Clicked"), planted.posting(title="Dated")
    planted.score(reader, clicked)
    planted.score(reader, dated)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, clicked, APPLIED)
        await mark(client, reader, dated, {**APPLIED, "happened_on": "2026-11-07"})
        # In Auckland the click is of November 8, and in UTC still of the 7th.
        with planted.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE lead_marks SET marked_at = CASE WHEN posting_id = :clicked "
                    "THEN timestamptz '2026-11-07 12:00Z' ELSE '2026-11-07 13:00Z' END "
                    "WHERE person_id = :person"
                ),
                {"clicked": clicked, "person": reader.id},
            )
        listed = await marks(client, reader, "applied")

    assert postings_of(listed) == [clicked, dated]


@pytest.mark.parametrize("kind", ["applied", "passed"])
async def test_a_day_a_mark_cannot_have_is_refused_in_words_a_person_can_act_on(
    planted: Planted, kind: str
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    now = datetime.now(UTC)
    # Two days on is tomorrow or later wherever the person is.
    to_come = (now + timedelta(days=2)).date().isoformat()

    async with client_for(planted.database_url) as client:
        said = {}
        for day in ("0026-09-08", to_come):
            refused = await mark(client, reader, posting, {"kind": kind, "happened_on": day})
            assert refused.status_code == 422
            said[day] = [problem["msg"] for problem in refused.json()["detail"]]
        assert await leads(client, reader) == [posting]
        today = {"kind": kind, "happened_on": now.date().isoformat()}
        made = await mark(client, reader, posting, today)

    assert said == {
        "0026-09-08": ["The day cannot be before January 1, 2000: type the year in full"],
        to_come: ["The day cannot be after today: give the day it happened"],
    }
    assert made.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"kind": "starred"},
        {"kind": "applied", "reason": "Why not."},
        {"kind": "passed", "reason": "   "},
        {"kind": "passed", "reason": "a" * 201},
        {"kind": "passed", "note": "Too far."},
    ],
)
async def test_a_body_that_does_not_fit_is_refused(planted: Planted, body: dict[str, Any]) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        refused = await mark(client, reader, posting, body)
        assert await leads(client, reader) == [posting]

    assert refused.status_code == 422


@pytest.mark.parametrize(
    ("now", "says"),
    [(APPLIED, "you applied to it"), (PASSED, "you passed on it")],
)
async def test_an_undo_that_names_an_earlier_mark_leaves_the_one_made_since(
    planted: Planted, now: dict[str, Any], says: str
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        shown = (await mark(client, reader, posting, PASSED)).json()["marked_at"]
        await undo(client, reader, posting)
        gone = await undo(client, reader, posting, shown)
        made = (await mark(client, reader, posting, now)).json()

        refused = await undo(client, reader, posting, shown)
        assert (await marks(client, reader, now["kind"]))["marks"] == [made]

        assert (await undo(client, reader, posting, made["marked_at"])).status_code == 204
        assert await leads(client, reader) == [posting]

    assert (gone.status_code, gone.json()) == (404, {"detail": "no such mark"})
    assert refused.status_code == 409
    assert refused.json() == {
        "detail": f"This job has a newer mark than the one shown: {says}. Nothing was undone.",
        "marked": now["kind"],
    }


@pytest.mark.parametrize("made", ["2026-11-01T05:30:00Z", "2026-11-01T06:30:00.000001Z"])
async def test_a_mark_made_in_an_hour_that_clocks_repeat_can_be_undone(
    planted: Planted, made: str
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    # Clocks in New York show 01:30 at both of these moments.
    in_new_york = make_url(planted.database_url).update_query_dict(
        {"options": "-c timezone=America/New_York"}
    )
    async with client_for(in_new_york.render_as_string(hide_password=False)) as client:
        await mark(client, reader, posting, APPLIED)
        with planted.engine.begin() as connection:
            connection.execute(
                text("UPDATE lead_marks SET marked_at = :made WHERE person_id = :person"),
                {"made": made, "person": reader.id},
            )
        [shown] = (await marks(client, reader, "applied"))["marks"]

        assert (await undo(client, reader, posting, shown["marked_at"])).status_code == 204


async def test_an_undo_that_names_the_first_moment_there_is_takes_nothing_back(
    planted: Planted,
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    async with client_for(planted.database_url) as client:
        await mark(client, reader, posting, APPLIED)

        refused = await undo(client, reader, posting, "0001-01-01T00:00:00+05:00")

    assert refused.status_code == 409


@pytest.mark.parametrize("marked_at", ["yesterday", "2026-12-24T10:00:00"])
async def test_an_undo_that_names_no_moment_is_refused(planted: Planted, marked_at: str) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, posting, PASSED)
        assert (await undo(client, reader, posting, marked_at)).status_code == 422
        assert await leads(client, reader) == []


@pytest.mark.parametrize("posting", [0, -1, 2**63, "one"])
async def test_a_posting_number_no_posting_could_have_is_refused(
    planted: Planted, posting: int | str
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        put = await client.put(f"/marks/{posting}", json=APPLIED, headers=reader.headers)
        deleted = await client.delete(f"/marks/{posting}", headers=reader.headers)

    assert (put.status_code, deleted.status_code) == (422, 422)


async def test_every_route_asks_for_a_sign_in(planted: Planted) -> None:
    posting = planted.posting()

    async with client_for(planted.database_url) as client:
        answers = [
            await client.get("/marks", params={"kind": "applied"}),
            await client.put(f"/marks/{posting}", json=APPLIED),
            await client.delete(f"/marks/{posting}"),
        ]

    assert {(answer.status_code, answer.content) for answer in answers} == {(401, REFUSED_BODY)}


async def test_a_reason_is_kept_out_of_the_logs(
    planted: Planted, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reader = planted.person()
    posting = planted.posting(published=START)
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        kept = await mark(
            client, reader, posting, {"kind": "passed", "reason": "A private reason."}
        )

    assert kept.json()["reason"] == "A private reason."
    assert "private reason" not in caplog.text
