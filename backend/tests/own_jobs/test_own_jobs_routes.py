"""The requests that add, correct, close and remove a job of a person's own."""

import asyncio
import json
import logging
import secrets
from collections.abc import Coroutine, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import httpx
import pytest
from planted_everywhere import Rows, every_row, plant
from planted_leads import START, Planted, Reader, client_for
from resume_service import Someone
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from table_rows import run
from waiting_sessions import another_connection, until_waiting

from job_board.postings.own import MAX_DESCRIPTION_LENGTH, MOST_JOBS
from job_board.postings.reading import text_to_write_from, whole_postings
from job_board.table_codes import OWN
from job_board.text.web_address import MAX_ADDRESS_LENGTH
from job_board.web.recognized_refusals import NO_SUCH_LEAD

A_JOB = {"title": "Harbour Engineer", "company": "Quillfeather"}
AN_ADDRESS = "https://careers.example.com/jobs/harbour-engineer?ref=a%20b#apply"
EVERY_DETAIL = {
    "location": "Lisbon",
    "workplace": "hybrid",
    "url": AN_ADDRESS,
    "description": "Keep the harbour lit.",
    "pay_summary": "$150,000 to $180,000 a year",
    "found_on": "2026-10-03",
    "published_on": "2026-10-01",
    "closed_on": "2026-10-20",
}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def add(client: httpx.AsyncClient, reader: Reader, **said: Any) -> httpx.Response:
    return await client.post("/own-jobs", json={**A_JOB, **said}, headers=reader.headers)


async def added(client: httpx.AsyncClient, reader: Reader, **said: Any) -> int:
    answer = await add(client, reader, **said)
    assert answer.status_code == 201, answer.text
    posting: int = answer.json()["posting_id"]
    return posting


async def correct(
    client: httpx.AsyncClient, reader: Reader, posting: int, **said: Any
) -> httpx.Response:
    return await client.patch(f"/own-jobs/{posting}", json=said, headers=reader.headers)


async def remove(
    client: httpx.AsyncClient, reader: Reader, posting: int, losing: int | None = None
) -> httpx.Response:
    """``losing`` is how many updates the person was told would go, if any."""
    said = {} if losing is None else {"losing": losing}
    return await client.delete(f"/own-jobs/{posting}", params=said, headers=reader.headers)


async def listed(client: httpx.AsyncClient, reader: Reader) -> dict[int, dict[str, Any]]:
    answer = await client.post("/leads/search", json={}, headers=reader.headers)
    return {lead["posting_id"]: lead for lead in answer.json()["leads"]}


def kept(planted: Planted, posting: int) -> Any:
    (row,) = run(planted.database_url, "SELECT * FROM postings WHERE id = :id", id=posting)
    return row


def noon(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), time(12), UTC)


async def test_a_title_and_a_company_are_all_that_a_job_needs(planted: Planted) -> None:
    reader = planted.person()
    before = datetime.now(UTC)
    async with client_for(planted.database_url) as client:
        answer = await add(client, reader)
    assert answer.status_code == 201
    posting = answer.json()["posting_id"]
    assert answer.json() == {"posting_id": posting, **A_JOB}
    row = kept(planted, posting)
    assert (row.person_id, row.source, row.board) == (reader.id, OWN, "")
    assert (row.url, row.content_html, row.location, row.workplace) == ("", None, None, None)
    assert (row.pay_summary, row.first_published_at, row.closed_at) == (None, None, None)
    assert row.source_updated_at is None  # it did not change since it was added
    assert row.expires_at is None
    assert before <= row.first_seen_at == row.last_seen_at <= datetime.now(UTC)


async def test_every_detail_that_a_person_gives_is_kept(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        row = kept(planted, await added(client, reader, **EVERY_DETAIL))
    assert (row.location, row.workplace, row.url) == ("Lisbon", "hybrid", AN_ADDRESS)
    assert row.pay_summary == EVERY_DETAIL["pay_summary"]
    assert row.content_html == "Keep the harbour lit."
    assert row.first_seen_at == row.last_seen_at == noon("2026-10-03")
    assert row.first_published_at == noon("2026-10-01")
    assert row.closed_at == noon("2026-10-20")
    # The fetcher closes any posting that is past its expiry, whoever's it is.
    assert row.expires_at is None


async def test_no_day_that_a_person_gives_is_kept_as_a_time_to_come(planted: Planted) -> None:
    reader = planted.person()
    # The latest day it is anywhere, which can be tomorrow's in UTC.
    today = (datetime.now(UTC) + timedelta(hours=14)).date().isoformat()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, found_on=today, published_on=today, closed_on=today)
    row = kept(planted, posting)
    assert max(row.first_seen_at, row.first_published_at, row.closed_at) <= datetime.now(UTC)


async def test_a_job_that_closed_before_it_was_added_was_not_found_after_it_closed(
    planted: Planted,
) -> None:
    async with client_for(planted.database_url) as client:
        posting = await added(client, planted.person(), closed_on="2026-10-20")
    row = kept(planted, posting)
    assert row.first_seen_at == row.closed_at


WRONG: dict[str, tuple[dict[str, Any], str]] = {
    "no title": ({"title": None}, "Input should be a valid string"),
    "blank title": ({"title": " \u200b "}, "A title cannot be blank"),
    "long title": ({"title": "a" * 301}, "A title can be at most 300 characters"),
    "long company": ({"company": "a" * 301}, "A company can be at most 300 characters"),
    "long place": ({"location": "a" * 301}, "A place can be at most 300 characters"),
    "long pay": ({"pay_summary": "9" * 301}, "A line about pay can be at most 300 characters"),
    "long text": (
        {"description": "a" * (MAX_DESCRIPTION_LENGTH + 1)},
        "A description can be at most 24000 characters",
    ),
    "long address": (
        {"url": "https://example.com/".ljust(MAX_ADDRESS_LENGTH + 1, "a")},
        "An address can be at most 2048 characters",
    ),
    "day to come": ({"found_on": "2999-01-01"}, "The day cannot be after today"),
    "year typed short": (
        {"closed_on": "0026-10-01"},
        "The day cannot be before January 1, 2000: type the year in full",
    ),
}


@pytest.mark.parametrize(("said", "why"), WRONG.values(), ids=WRONG)
async def test_what_cannot_be_kept_is_refused_with_why(
    planted: Planted, said: dict[str, Any], why: str
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader)
        before = kept(planted, posting)
        answers = [
            await add(client, reader, **said),
            await correct(client, reader, posting, **said),
        ]
    assert [answer.status_code for answer in answers] == [422, 422]
    assert [[one["msg"] for one in answer.json()["detail"]] for answer in answers] == [[why]] * 2
    assert kept(planted, posting) == before


@pytest.mark.parametrize("missing", ["title", "company"])
async def test_a_job_with_no_title_or_no_company_is_refused(planted: Planted, missing: str) -> None:
    async with client_for(planted.database_url) as client:
        answer = await client.post(
            "/own-jobs",
            json={name: said for name, said in A_JOB.items() if name != missing},
            headers=planted.person().headers,
        )
    assert answer.status_code == 422
    assert answer.json()["detail"][0]["loc"] == ["body", missing]


PASTED = """The harbour needs an engineer who knows <lamps> & "lenses".

<script>alert('the day shift')</script>
Fish &amp; chips on Fridays; 3 < 4, and 5 > 4.\r
<!-- the night shift -->
<p hidden>Tides</p>\tand currents"""


async def test_a_text_reaches_a_model_with_every_word_that_was_pasted(planted: Planted) -> None:
    async with client_for(planted.database_url) as client:
        posting = await added(client, planted.person(), description=PASTED)
    engine = create_async_engine(planted.database_url)
    async with AsyncSession(engine) as session:
        chosen = await whole_postings(session, [posting])
    await engine.dispose()
    description = text_to_write_from(chosen[posting]).partition("\nDescription: ")[2]
    # On one line, as each board's description is.
    assert description == " ".join(PASTED.split())


@pytest.mark.parametrize("blank", ["", " \n\t\n ", "\u200b\n\u200b", None])
async def test_a_text_of_nothing_is_no_text(planted: Planted, blank: str | None) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, description=blank)
        assert kept(planted, posting).content_html is None
        await correct(client, reader, posting, description="Keep the harbour lit.")
        assert kept(planted, posting).content_html is not None
        await correct(client, reader, posting, description=blank)
    assert kept(planted, posting).content_html is None


async def test_the_longest_text_is_taken_in_any_alphabet(planted: Planted) -> None:
    async with client_for(planted.database_url) as client:
        # Four bytes each, as no letter is longer.
        posting = await added(
            client, planted.person(), description="\U00020000" * MAX_DESCRIPTION_LENGTH
        )
    assert len(kept(planted, posting).content_html) == MAX_DESCRIPTION_LENGTH


SECOND_SPELLING = {"title": "harbour  engineer!", "company": "QUILLFEATHER, Inc."}


async def test_the_same_words_are_taken_once_and_the_answer_names_the_first(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        first = await added(client, reader, location="Lisbon")
        elsewhere = await added(client, reader, location="Porto")
        before = every_row(planted.database_url)
        answers = [
            await add(client, reader, **SECOND_SPELLING, location="lisbon"),
            await correct(client, reader, elsewhere, **SECOND_SPELLING, location="Lisbon"),
        ]
    said = {
        "detail": "You already added this job: Harbour Engineer at Quillfeather.",
        "first": {"posting_id": first, **A_JOB},
    }
    assert [(answer.status_code, answer.json()) for answer in answers] == [(409, said)] * 2
    assert every_row(planted.database_url) == before


async def test_a_jobs_own_words_do_not_stand_in_the_way_of_its_correction(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader)
        answer = await correct(client, reader, posting, **SECOND_SPELLING)
    assert (answer.status_code, answer.json()) == (200, {"posting_id": posting, **SECOND_SPELLING})


async def test_a_job_sent_twice_at_once_is_added_once(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        answers = await asyncio.gather(*(add(client, reader) for _ in range(5)))
    assert sorted(answer.status_code for answer in answers) == [201, 409, 409, 409, 409]
    (theirs,) = run(
        planted.database_url, "SELECT count(*) FROM postings WHERE person_id = :id", id=reader.id
    )
    assert theirs.count == 1


async def test_two_people_can_add_one_job_at_one_address_and_neither_learns_of_the_other(
    planted: Planted,
) -> None:
    async with client_for(planted.database_url) as client:
        answers = [await add(client, planted.person(), url=AN_ADDRESS) for _ in range(2)]
    assert [answer.status_code for answer in answers] == [201, 201]
    one, other = (answer.json() for answer in answers)
    assert one.pop("posting_id") != other.pop("posting_id")
    assert one == other == A_JOB


async def test_a_person_can_have_so_many_jobs_and_no_more(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    planted.posting(owner=other)
    run(
        planted.database_url,
        "INSERT INTO postings (person_id, source, board, external_id, title, company_name, url, "
        "first_seen_at, last_seen_at) SELECT :person, 'own', '', :these || n, 'Engineer ' || n, "
        "'Quillfeather', '', now(), now() FROM generate_series(2, :most) AS n",
        person=reader.id,
        these=secrets.token_hex(4),
        most=MOST_JOBS,
    )
    async with client_for(planted.database_url) as client:
        last = await added(client, reader)
        one_more = await add(client, reader, location="Porto")
        again = await add(client, reader)
        await remove(client, reader, last)
        in_its_place = await add(client, reader, location="Porto")
    assert (one_more.status_code, one_more.json()) == (
        409,
        {"detail": "You have added 2,000 jobs, the most you can have. Remove one to add another."},
    )
    # One they have is named all the same, which is more use to them than the limit.
    assert again.json()["first"]["posting_id"] == last
    assert in_its_place.status_code == 201


async def test_a_correction_changes_what_it_says_and_nothing_else(planted: Planted) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, **EVERY_DETAIL)
        before = kept(planted, posting)._asdict()
        answer = await correct(client, reader, posting, location="Porto", pay_summary=None)
        after = kept(planted, posting)._asdict()
    assert (answer.status_code, answer.json()) == (200, {"posting_id": posting, **A_JOB})
    changed = {name: value for name, value in after.items() if value != before[name]}
    assert changed.pop("source_updated_at") is not None
    assert changed == {
        "location": "Porto",
        "pay_summary": None,
        "job_key": "quillfeather|harbourengineer|porto",
    }


@pytest.mark.parametrize(
    ("said", "changes"),
    [
        ({"description": "Keep the harbour lit, and the canal."}, True),
        ({"title": "Canal Engineer"}, True),
        ({"workplace": None}, True),
        ({"description": EVERY_DETAIL["description"], "title": A_JOB["title"]}, False),
        ({"url": None, "found_on": "2026-10-04", "published_on": None}, False),
    ],
    ids=["text", "title", "workplace", "the same words again", "what no rating reads"],
)
async def test_a_lead_says_that_it_changed_once_a_correction_changes_what_was_rated(
    planted: Planted, said: dict[str, Any], changes: bool
) -> None:
    reader = planted.person()
    details = {name: value for name, value in EVERY_DETAIL.items() if name != "closed_on"}
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, **details)
        planted.score(reader, posting, scored_at=noon("2026-10-05"))
        assert (await listed(client, reader))[posting]["changed_since_rated"] is False
        assert (await correct(client, reader, posting, **said)).status_code == 200
        assert (await listed(client, reader))[posting]["changed_since_rated"] is changes


async def test_a_closed_job_leaves_the_list_and_comes_back_once_it_is_open_again(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, description="Keep the harbour lit.")
        planted.score(reader, posting)
        await correct(client, reader, posting, closed_on="2026-10-20")
        assert kept(planted, posting).closed_at == noon("2026-10-20")
        assert posting not in await listed(client, reader)
        await correct(client, reader, posting, closed_on=None)
        assert kept(planted, posting).closed_at is None
        assert posting in await listed(client, reader)


async def test_what_was_done_with_a_job_stays_on_it_when_its_words_are_corrected(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader)
        planted.star(reader, posting)
        await client.put(f"/marks/{posting}", json={"kind": "applied"}, headers=reader.headers)
        await correct(client, reader, posting, title="Canal Engineer")
        standing = await client.get(f"/leads/{posting}/standing", headers=reader.headers)
        assert standing.json()["starred"] is True
        assert standing.json()["mark"]["kind"] == "applied"


async def test_what_was_done_with_a_boards_posting_covers_a_job_while_the_words_are_the_same(
    planted: Planted,
) -> None:
    reader = planted.person()
    listed_too = planted.posting(title="Harbour Engineer", company="Quillfeather", location=None)
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, found_on=START.date().isoformat())
        await client.put(f"/marks/{listed_too}", json={"kind": "applied"}, headers=reader.headers)

        async def mark_on_it() -> Any:
            standing = await client.get(f"/leads/{posting}/standing", headers=reader.headers)
            return standing.json()["mark"]

        assert (await mark_on_it())["posting_id"] == listed_too
        await correct(client, reader, posting, title="Canal Engineer")
        assert await mark_on_it() is None
        await correct(client, reader, posting, title="Harbour Engineer")
        assert (await mark_on_it())["posting_id"] == listed_too


async def test_what_a_person_keeps_on_a_job_stays_on_it_once_a_board_lists_it(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    said = {"own_fit": 4, "note": "Ask about the tide."}
    async with client_for(planted.database_url) as client:
        own = await added(client, reader)
        planted.star(reader, own)
        planted.note(reader, own, **said)
        document = planted.document(reader, own)
        boards = planted.posting(title="Harbour Engineer", company="Quillfeather", location=None)
        planted.score(someone, boards)

        async def in_the_list(who: Reader) -> dict[int, list[Any]]:
            names = ("starred", "own_fit", "noted", "keeps_documents")
            leads = (await listed(client, who)).items()
            return {posting: [lead[name] for name in names] for posting, lead in leads}

        async def beside_it(who: Reader) -> tuple[dict[str, Any], list[int]]:
            """What is said in the note, and the documents."""
            note = await client.get(f"/leads/{boards}/note", headers=who.headers)
            documents = await client.get(f"/leads/{boards}/documents", headers=who.headers)
            assert (note.status_code, documents.status_code) == (200, 200)
            filled = {name: value for name, value in note.json().items() if value is not None}
            return filled, [one["id"] for one in documents.json()]

        assert await in_the_list(reader) == {boards: [True, 4, True, True]}
        assert await beside_it(reader) == (said, [document])
        assert await in_the_list(someone) == {boards: [False, None, False, False]}
        assert await beside_it(someone) == ({}, [])


def _without_what_stands_on(posting: int, rows: Rows) -> Rows:
    """The rows but for the posting and what is on it, and a question about it asked of no job."""
    left: Rows = {}
    marks = {
        row["id"] for row in map(json.loads, rows["lead_marks"]) if row["posting_id"] == posting
    }
    for table, kept_rows in rows.items():
        for row in map(json.loads, kept_rows):
            if table == "lead_questions" and row["about_posting_id"] == posting:
                row["about_posting_id"] = None
            on_it = posting in (row.get("posting_id"), table == "postings" and row["id"])
            if not on_it and row.get("mark_id") not in marks:
                left.setdefault(table, set()).add(json.dumps(row, sort_keys=True))
    return left


async def test_removing_a_job_takes_all_that_is_on_it_and_nothing_on_a_boards_posting(
    planted: Planted,
) -> None:
    listed_too = planted.posting(title="Harbour Engineer", company="Quillfeather", location=None)
    someone = Someone(planted.database_url)
    plant(planted.database_url, someone, listed_too, f"a-tag-{secrets.token_hex(4)}")
    reader = Reader(someone.person_id(), someone.headers)
    (own,) = run(
        planted.database_url, "SELECT id FROM postings WHERE person_id = :id", id=reader.id
    )
    before = _without_what_stands_on(own.id, every_row(planted.database_url))
    async with client_for(planted.database_url) as client:
        answer = await remove(client, reader, own.id, losing=1)
        assert (answer.status_code, answer.content) == (204, b"")
        after = _without_what_stands_on(-1, every_row(planted.database_url))
        again = await remove(client, reader, own.id, losing=1)
    assert after == before
    assert (again.status_code, again.json()) == (404, {"detail": NO_SUCH_LEAD})
    someone.remove()


async def test_a_job_whose_application_has_updates_is_removed_once_the_person_knows_how_many_go(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader)
        await client.put(f"/marks/{posting}", json={"kind": "applied"}, headers=reader.headers)
        for _ in range(2):
            await client.post(
                f"/marks/{posting}/updates",
                json={"happened_on": "2026-10-01", "stage": "heard-back"},
                headers=reader.headers,
            )
        before = every_row(planted.database_url)
        refused = await remove(client, reader, posting, losing=1)
        assert (refused.status_code, refused.json()) == (
            409,
            {
                "detail": "Your application to this job has 2 updates, which would go with it. "
                "Nothing was removed.",
                "updates": 2,
            },
        )
        assert every_row(planted.database_url) == before
        assert (await remove(client, reader, posting, losing=2)).status_code == 204
    left = run(planted.database_url, "SELECT 1 FROM postings WHERE id = :id", id=posting)
    assert left == []


@contextmanager
def in_another_request(planted: Planted, reader: Reader) -> Iterator[Connection]:
    """A connection that has the person's turn, as any request that writes for them does."""
    with another_connection(planted.database_url) as other:
        take = text("SELECT 1 FROM people WHERE id = :person FOR NO KEY UPDATE")
        other.execute(take, {"person": reader.id})
        yield other


async def once_it_ends(
    planted: Planted, other: Connection, sent: Coroutine[Any, Any, httpx.Response]
) -> httpx.Response:
    """The answer to a request that has to wait until ``other`` commits."""
    answer = asyncio.create_task(sent)
    await until_waiting(planted.database_url, other)
    other.commit()
    return await answer


async def test_a_job_is_not_given_the_words_of_one_that_is_added_at_the_same_time(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader)
        with in_another_request(planted, reader) as other:
            other.execute(
                text(
                    "INSERT INTO postings (person_id, source, board, external_id, title, "
                    "company_name, url, first_seen_at, last_seen_at) VALUES (:person, 'own', '', "
                    ":external, 'Dock Engineer', 'Quillfeather', '', now(), now())"
                ),
                {"person": reader.id, "external": secrets.token_hex(8)},
            )
            answer = await once_it_ends(
                planted, other, correct(client, reader, posting, title="Dock Engineer")
            )
    assert (answer.status_code, kept(planted, posting).title) == (409, "Harbour Engineer")


async def test_a_job_whose_application_gets_an_update_at_the_same_time_is_not_removed(
    planted: Planted,
) -> None:
    reader = planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader)
        planted.keep(reader, posting, {})
        with in_another_request(planted, reader) as other:
            other.execute(
                text(
                    "INSERT INTO application_updates (mark_id, happened_on, stage) "
                    "SELECT id, '2026-10-01', 'heard-back' FROM lead_marks WHERE posting_id = :id"
                ),
                {"id": posting},
            )
            answer = await once_it_ends(planted, other, remove(client, reader, posting, losing=0))
    assert (answer.status_code, answer.json()["updates"]) == (409, 1)
    assert kept(planted, posting).title == "Harbour Engineer"


async def test_only_ones_own_updates_are_counted(planted: Planted) -> None:
    """A mark of somebody else's could stand there by a fault alone, and must not stop the owner."""
    owner, stranger = planted.person(), planted.person()
    async with client_for(planted.database_url) as client:
        posting = await added(client, owner)
        planted.keep(stranger, posting, {})
        run(
            planted.database_url,
            "INSERT INTO application_updates (mark_id, happened_on, stage) "
            "SELECT id, '2026-10-01', 'heard-back' FROM lead_marks WHERE posting_id = :id",
            id=posting,
        )
        assert (await remove(client, owner, posting)).status_code == 204


NOT_WEB_ADDRESSES = [
    "javascript:alert('made-up-secret')",
    "ftp://example.com/made-up-secret",
    "careers.example.com/made-up-secret",
    "//example.com/made-up-secret",
    "https://",
    "https:// /made-up-secret",
    "https://exa mple.com/made-up-secret",
    "https://example.com:99999/made-up-secret",
    "made-up-secret",
]


@pytest.mark.parametrize("address", NOT_WEB_ADDRESSES)
async def test_an_address_that_is_not_of_the_web_is_refused_and_not_repeated(
    planted: Planted, caplog: pytest.LogCaptureFixture, address: str
) -> None:
    caplog.set_level(logging.DEBUG)
    async with client_for(planted.database_url) as client:
        answer = await add(client, planted.person(), url=address)
    assert answer.status_code == 422
    assert [one["msg"] for one in answer.json()["detail"]] == [
        "An address must be a web address, which starts with https:// or http://"
    ]
    assert "made-up-secret" not in answer.text + caplog.text


@pytest.mark.parametrize(
    "address",
    [
        "http://example.com",
        "HTTPS://Example.com/Jobs",
        "https://example.com/ein job",
        "https://bücher.example/stelle",
        "https://[2001:db8::1]:8080/jobs",
        "https://example.com/jobs?a=1&b=<2>",
    ],
)
async def test_a_web_address_is_kept_as_it_was_given(planted: Planted, address: str) -> None:
    async with client_for(planted.database_url) as client:
        posting = await added(client, planted.person(), url=f" {address}\n")
    assert kept(planted, posting).url == address


async def test_no_log_and_no_error_holds_an_address_whatever_fails(
    planted: Planted, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reader = planted.person()
    secret = "https://careers.example.com/made-up-secret"
    async with client_for(planted.database_url) as client:
        posting = await added(client, reader, url=secret)
        said = [await add(client, reader, url=secret), await add(client, reader, url=secret, x=1)]
        run(
            planted.database_url,
            "ALTER TABLE postings ADD CONSTRAINT refuses CHECK (title <> 'Refused')",
        )
        try:
            with pytest.raises(IntegrityError) as adding:
                await add(client, reader, title="Refused", url=secret)
            with pytest.raises(IntegrityError) as correcting:
                await correct(client, reader, posting, title="Refused", url=f"{secret}/2")
        finally:
            run(planted.database_url, "ALTER TABLE postings DROP CONSTRAINT refuses")
    assert [answer.status_code for answer in said] == [409, 422]
    written = "".join(answer.text for answer in said) + caplog.text
    assert "made-up-secret" not in f"{written}{adding.value}{correcting.value}"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/own-jobs"),
        ("POST", "/own-jobs"),
        ("GET", "/own-jobs/1"),
        ("PATCH", "/own-jobs/1"),
        ("DELETE", "/own-jobs/1"),
    ],
)
async def test_nobody_is_let_in_without_a_token(planted: Planted, method: str, path: str) -> None:
    async with client_for(planted.database_url) as client:
        answer = await client.request(method, path, json=A_JOB)
    assert (answer.status_code, answer.content) == (401, b'{"detail":"sign-in required"}')
