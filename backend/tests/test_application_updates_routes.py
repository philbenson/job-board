"""The routes for what happened after a person applied: dated updates on one application."""

import asyncio
import logging
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args

import httpx
import pytest
from planted_leads import Planted, Reader, client_for
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

from job_board.marks.updates import MAX_UPDATES, Stage, today_somewhere

REFUSED_BODY = b'{"detail":"sign-in required"}'
HEARD_BACK = {"happened_on": "2026-09-08", "stage": "heard-back"}
INTERVIEW = {"happened_on": "2026-09-15", "stage": "interview", "note": "With the harbour team."}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def applied(
    client: httpx.AsyncClient, planted: Planted, reader: Reader, kind: str = "applied"
) -> int:
    """A posting the person has marked, as applied for unless it says otherwise."""
    # A title of its own, since postings alike in company, title and place are one job.
    posting = planted.posting(title=f"Engineer {len(planted.postings)}")
    planted.score(reader, posting)
    made = await client.put(f"/marks/{posting}", json={"kind": kind}, headers=reader.headers)
    assert made.status_code == 200
    return posting


async def add(
    client: httpx.AsyncClient, reader: Reader, posting: int, body: dict[str, Any]
) -> httpx.Response:
    return await client.post(f"/marks/{posting}/updates", json=body, headers=reader.headers)


async def correct(
    client: httpx.AsyncClient, reader: Reader, posting: int, update: int, body: dict[str, Any]
) -> httpx.Response:
    return await client.put(f"/marks/{posting}/updates/{update}", json=body, headers=reader.headers)


async def remove(
    client: httpx.AsyncClient, reader: Reader, posting: int, update: int
) -> httpx.Response:
    return await client.delete(f"/marks/{posting}/updates/{update}", headers=reader.headers)


async def undo(
    client: httpx.AsyncClient, reader: Reader, posting: int, losing: int | None = None
) -> httpx.Response:
    """Take the mark back, saying how many updates the person was told would go, if any."""
    said = {} if losing is None else {"losing": losing}
    return await client.delete(f"/marks/{posting}", params=said, headers=reader.headers)


async def listed(
    client: httpx.AsyncClient, reader: Reader, kind: str = "applied"
) -> dict[int, list[dict[str, Any]]]:
    """The updates on each of the person's marks of one kind, as the list gives them."""
    answer = await client.get("/marks", params={"kind": kind}, headers=reader.headers)
    assert answer.status_code == 200
    return {mark["posting_id"]: mark["updates"] for mark in answer.json()["marks"]}


async def test_an_update_is_listed_with_its_application_until_it_is_removed(
    planted: Planted,
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting, other = [await applied(client, planted, reader) for _ in range(2)]
        before = datetime.now(UTC)
        made = await add(client, reader, posting, INTERVIEW)
        plain = await add(client, reader, posting, HEARD_BACK)
        assert (made.status_code, plain.status_code) == (201, 201)
        while_there = await listed(client, reader)
        again = await client.put(
            f"/marks/{posting}", json={"kind": "applied"}, headers=reader.headers
        )
        gone = await remove(client, reader, posting, made.json()["id"])
        after = await listed(client, reader)

    assert made.json() == {
        "id": made.json()["id"],
        **INTERVIEW,
        "written_at": made.json()["written_at"],
    }
    assert plain.json()["note"] is None
    assert datetime.fromisoformat(made.json()["written_at"]) > before - timedelta(minutes=1)
    assert while_there == {posting: [made.json(), plain.json()], other: []}
    assert again.json()["updates"] == while_there[posting]
    assert (gone.status_code, gone.content) == (204, b"")
    assert after == {posting: [plain.json()], other: []}


async def test_updates_are_listed_by_day_then_the_one_written_last_then_the_highest_number(
    planted: Planted,
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        numbers = []
        for day in ("2026-09-10", "2026-09-12", "2026-09-10", "2026-09-10", "2026-09-01"):
            made = await add(client, reader, posting, {**HEARD_BACK, "happened_on": day})
            numbers.append(made.json()["id"])
        first, newest_day, second, third, oldest_day = numbers
        # Written last of its day for all its number is the lowest, and two written at once.
        with planted.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE application_updates SET written_at = CASE WHEN id = :first "
                    "THEN timestamptz '2026-09-20 12:00Z' ELSE '2026-09-19 12:00Z' END "
                    "WHERE id = ANY(:day)"
                ),
                {"first": first, "day": [first, second, third]},
            )
        updates = (await listed(client, reader))[posting]

    assert [update["id"] for update in updates] == [newest_day, first, third, second, oldest_day]


async def test_a_corrected_update_takes_all_it_is_given_and_keeps_when_it_was_written(
    planted: Planted,
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        made = (await add(client, reader, posting, INTERVIEW)).json()
        left = (await add(client, reader, posting, INTERVIEW)).json()
        corrected = await correct(client, reader, posting, made["id"], HEARD_BACK)
        updates = (await listed(client, reader))[posting]

    assert corrected.status_code == 200
    assert corrected.json() == {**made, **HEARD_BACK, "note": None}
    assert updates == [left, corrected.json()]


async def test_only_an_application_of_the_persons_own_has_updates(planted: Planted) -> None:
    """A pass, another person's application and a posting never marked all answer alike."""
    reader, stranger = planted.person(), planted.person()

    async with client_for(planted.database_url) as client:
        passed = await applied(client, planted, reader, kind="passed")
        anothers = await applied(client, planted, stranger)
        theirs = (await add(client, stranger, anothers, INTERVIEW)).json()
        answers = [
            answer
            for posting in (passed, anothers, planted.posting())
            for answer in (
                await add(client, reader, posting, HEARD_BACK),
                await correct(client, reader, posting, theirs["id"], HEARD_BACK),
                await remove(client, reader, posting, theirs["id"]),
            )
        ]
        assert await listed(client, reader, "passed") == {passed: []}
        assert await listed(client, stranger) == {anothers: [theirs]}

    assert {(answer.status_code, answer.json()["detail"]) for answer in answers} == {
        (404, "no such mark")
    }


async def test_an_update_is_changed_only_through_the_application_it_is_on(
    planted: Planted,
) -> None:
    reader, stranger = planted.person(), planted.person()

    async with client_for(planted.database_url) as client:
        posting, other = [await applied(client, planted, reader) for _ in range(2)]
        anothers = await applied(client, planted, stranger)
        on_other = (await add(client, reader, other, INTERVIEW)).json()
        theirs = (await add(client, stranger, anothers, INTERVIEW)).json()
        answers = [
            answer
            for update in (on_other["id"], theirs["id"], 2**63 - 1)
            for answer in (
                await correct(client, reader, posting, update, HEARD_BACK),
                await remove(client, reader, posting, update),
            )
        ]
        assert await listed(client, reader) == {posting: [], other: [on_other]}
        assert await listed(client, stranger) == {anothers: [theirs]}

    assert {(answer.status_code, answer.json()["detail"]) for answer in answers} == {
        (404, "no such update")
    }


async def test_an_application_holds_so_many_updates_however_many_arrive_at_once(
    planted: Planted,
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        with planted.engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO application_updates (mark_id, happened_on, stage) "
                    "SELECT id, '2026-09-01', 'interview' FROM lead_marks, "
                    "generate_series(1, :many) WHERE posting_id = :posting"
                ),
                {"many": MAX_UPDATES - 1, "posting": posting},
            )
        answers = await asyncio.gather(
            *(add(client, reader, posting, HEARD_BACK) for _ in range(4))
        )
        updates = (await listed(client, reader))[posting]
        corrected = await correct(client, reader, posting, updates[0]["id"], INTERVIEW)

    assert sorted(answer.status_code for answer in answers) == [201, 409, 409, 409]
    assert {answer.json()["detail"] for answer in answers if answer.status_code == 409} == {
        "This application has 50 updates, the most it can hold. Remove one to add another."
    }
    assert len(updates) == MAX_UPDATES
    assert corrected.status_code == 200


@pytest.mark.parametrize("change", ["add", "correct", "remove"])
async def test_every_change_waits_for_the_persons_other_changes(
    planted: Planted, change: str
) -> None:
    """An undo counts the updates it would lose, so none may be written while it counts."""
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        there = (await add(client, reader, posting, INTERVIEW)).json()["id"]
        changes = {
            "add": lambda: add(client, reader, posting, HEARD_BACK),
            "correct": lambda: correct(client, reader, posting, there, HEARD_BACK),
            "remove": lambda: remove(client, reader, posting, there),
        }
        with planted.engine.begin() as marking:
            marking.execute(
                text("SELECT 1 FROM people WHERE id = :id FOR NO KEY UPDATE"), {"id": reader.id}
            )
            changing = asyncio.create_task(changes[change]())
            finished, _ = await asyncio.wait({changing}, timeout=0.5)
            assert not finished
        assert (await changing).is_success


async def test_the_updates_of_a_page_of_applications_are_read_in_one_statement(
    planted: Planted,
) -> None:
    reader = planted.person()
    statements: list[str] = []

    def keep(_connection: object, _cursor: object, statement: str, *_rest: object) -> None:
        if "FROM application_updates" in statement:
            statements.append(statement)

    async with client_for(planted.database_url) as client:
        for _ in range(3):
            posting = await applied(client, planted, reader)
            await add(client, reader, posting, HEARD_BACK)
        event.listen(Engine, "before_cursor_execute", keep)
        try:
            found = await listed(client, reader)
            assert len(statements) == 1
            await listed(client, reader, "passed")
        finally:
            event.remove(Engine, "before_cursor_execute", keep)

    assert [len(updates) for updates in found.values()] == [1, 1, 1]
    assert len(statements) == 1


@pytest.mark.parametrize(
    "changed",
    [
        {"stage": "daydreaming"},
        {"stage": None},
        {"happened_on": None},
        {"happened_on": "2026-02-30"},
        {"note": "   "},
        {"note": "a" * 501},
        {"note": "One line.\nAnother."},
        {"reason": "Why not."},
    ],
)
async def test_an_update_that_does_not_fit_is_refused(
    planted: Planted, changed: dict[str, Any]
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        there = (await add(client, reader, posting, INTERVIEW)).json()
        added = await add(client, reader, posting, {**HEARD_BACK, **changed})
        corrected = await correct(client, reader, posting, there["id"], {**HEARD_BACK, **changed})
        assert await listed(client, reader) == {posting: [there]}

    assert (added.status_code, corrected.status_code) == (422, 422)


async def test_a_day_that_cannot_be_is_refused_in_words_a_person_can_act_on(
    planted: Planted,
) -> None:
    reader = planted.person()
    # Two days on is tomorrow or later wherever the person is.
    to_come = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        said = {}
        for day in ("0026-09-08", "1999-12-31", to_come):
            refused = await add(client, reader, posting, {**HEARD_BACK, "happened_on": day})
            assert refused.status_code == 422
            said[day] = [problem["msg"] for problem in refused.json()["detail"]]
        oldest = await add(client, reader, posting, {**HEARD_BACK, "happened_on": "2000-01-01"})
        today = datetime.now(UTC).date().isoformat()
        newest = await add(client, reader, posting, {**HEARD_BACK, "happened_on": today})

    typed_short = "The day cannot be before January 1, 2000: type the year in full"
    assert said == {
        "0026-09-08": [typed_short],
        "1999-12-31": [typed_short],
        to_come: ["The day cannot be after today: add an update once it has happened"],
    }
    assert (oldest.status_code, newest.status_code) == (201, 201)


def test_today_is_the_day_it_is_where_the_day_starts_first() -> None:
    assert today_somewhere(datetime(2026, 12, 18, 9, 59, tzinfo=UTC)) == date(2026, 12, 18)
    assert today_somewhere(datetime(2026, 12, 18, 10, 0, tzinfo=UTC)) == date(2026, 12, 19)


def test_the_table_takes_exactly_the_stages_an_update_can_name(migrated_database_url: str) -> None:
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        check = connection.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = 'application_updates'::regclass "
                "AND conname = 'ck_application_updates_stage'"
            )
        ).scalar_one()
    engine.dispose()

    assert sorted(re.findall(r"'([^']+)'", check)) == sorted(get_args(Stage))


@pytest.mark.parametrize("losing", [None, 0, 1])
async def test_an_undo_that_would_lose_more_than_was_said_changes_nothing(
    planted: Planted, losing: int | None
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        for body in (HEARD_BACK, INTERVIEW):
            await add(client, reader, posting, body)
        before = await listed(client, reader)
        refused = await undo(client, reader, posting, losing)
        assert await listed(client, reader) == before

    assert refused.status_code == 409
    assert refused.json() == {
        "detail": (
            "This application has 2 updates, which would go with it. "
            "To undo it all the same, use its Undo among the jobs you applied to."
        ),
        "updates": 2,
    }


async def test_the_refusal_of_one_update_speaks_of_one(planted: Planted) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        await add(client, reader, posting, HEARD_BACK)
        refused = await undo(client, reader, posting)

    assert refused.json()["detail"].startswith("This application has 1 update, which would go")
    assert refused.json()["updates"] == 1


@pytest.mark.parametrize("losing", [2, 3])
async def test_an_undo_that_loses_no_more_than_was_said_goes_ahead(
    planted: Planted, losing: int
) -> None:
    """Fewer, as after one was removed in another tab, is less than the person agreed to."""
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting, other = [await applied(client, planted, reader) for _ in range(2)]
        for on in (posting, posting, other, other, other):
            await add(client, reader, on, HEARD_BACK)
        gone = await undo(client, reader, posting, losing)
        left = await listed(client, reader)

    assert gone.status_code == 204
    assert {on: len(updates) for on, updates in left.items()} == {other: 3}


@pytest.mark.parametrize("losing", [-1, "all"])
async def test_a_number_of_updates_there_cannot_be_is_refused(
    planted: Planted, losing: int | str
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        refused = await client.delete(
            f"/marks/{posting}", params={"losing": losing}, headers=reader.headers
        )
        assert await listed(client, reader) == {posting: []}

    assert refused.status_code == 422


@pytest.mark.parametrize("number", [0, -1, 2**63, "one"])
async def test_a_number_no_posting_or_update_could_have_is_refused(
    planted: Planted, number: int | str
) -> None:
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        answers = [
            await client.post(f"/marks/{number}/updates", json=HEARD_BACK, headers=reader.headers),
            *[
                answer
                for path in (f"/marks/{number}/updates/1", f"/marks/1/updates/{number}")
                for answer in (
                    await client.put(path, json=HEARD_BACK, headers=reader.headers),
                    await client.delete(path, headers=reader.headers),
                )
            ],
        ]

    assert [answer.status_code for answer in answers] == [422] * 5


async def test_every_route_asks_for_a_sign_in(planted: Planted) -> None:
    async with client_for(planted.database_url) as client:
        answers = [
            await client.post("/marks/1/updates", json=HEARD_BACK),
            await client.put("/marks/1/updates/1", json=HEARD_BACK),
            await client.delete("/marks/1/updates/1"),
        ]

    assert {(answer.status_code, answer.content) for answer in answers} == {(401, REFUSED_BODY)}


async def test_a_note_is_kept_out_of_the_logs(
    planted: Planted, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reader = planted.person()

    async with client_for(planted.database_url) as client:
        posting = await applied(client, planted, reader)
        kept = await add(client, reader, posting, {**HEARD_BACK, "note": "A private remark."})
        await correct(
            client,
            reader,
            posting,
            kept.json()["id"],
            {**HEARD_BACK, "note": "Another private remark."},
        )

    assert kept.json()["note"] == "A private remark."
    assert "private remark" not in caplog.text
