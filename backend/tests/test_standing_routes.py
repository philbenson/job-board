"""The route that says how one lead stands with the person: marked, starred, both or neither."""

import asyncio
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from planted_leads import Planted, Reader, client_for
from sqlalchemy import text
from test_marks_routes import KEPT_LEAD, mark, marks, undo

from job_board.marks.standing import LONGEST_WAIT_SECONDS

REPOSITORY = Path(__file__).resolve().parents[2]
UNTOUCHED = {"mark": None, "starred": False}
APPLIED = {"kind": "applied"}
PASSED = {"kind": "passed", "reason": "Too much travel."}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def read(client: httpx.AsyncClient, reader: Reader, posting: int | str) -> httpx.Response:
    return await client.get(f"/leads/{posting}/standing", headers=reader.headers)


async def standing(client: httpx.AsyncClient, reader: Reader, posting: int) -> dict[str, Any]:
    response = await read(client, reader, posting)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


async def star(client: httpx.AsyncClient, reader: Reader, posting: int) -> None:
    response = await client.put(f"/stars/{posting}", headers=reader.headers)
    assert response.status_code == 204


@pytest.mark.parametrize("body", [APPLIED, PASSED])
async def test_says_how_a_lead_stands_after_each_change(
    planted: Planted, body: dict[str, Any]
) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        assert await standing(client, reader, posting) == UNTOUCHED
        await star(client, reader, posting)
        assert await standing(client, reader, posting) == {"mark": None, "starred": True}
        made = (await mark(client, reader, posting, body)).json()
        assert await standing(client, reader, posting) == {"mark": made, "starred": True}
        await client.delete(f"/stars/{posting}", headers=reader.headers)
        assert await standing(client, reader, posting) == {"mark": made, "starred": False}
        await undo(client, reader, posting)
        assert await standing(client, reader, posting) == UNTOUCHED


async def test_a_mark_is_answered_as_the_list_of_marks_has_it(planted: Planted) -> None:
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        await mark(client, reader, posting, APPLIED)
        added = await client.post(
            f"/marks/{posting}/updates",
            json={"happened_on": "2026-09-10", "stage": "interview", "note": "By telephone."},
            headers=reader.headers,
        )
        assert added.status_code == 201
        planted.change(posting, closed_at="2026-09-12T12:00:00Z")
        [listed] = (await marks(client, reader, "applied"))["marks"]
        found = await standing(client, reader, posting)

    assert (listed["still_open"], len(listed["updates"])) == (False, 1)
    assert found == {"mark": listed, "starred": False}


async def test_what_was_done_on_another_board_counts(planted: Planted) -> None:
    reader = planted.person()
    one = planted.posting()
    twin = planted.posting(board="example-two", source="lever")
    another = planted.posting(title="Harbour Engineer")
    for posting in (one, twin, another):
        planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        await star(client, reader, one)
        made = (await mark(client, reader, one, APPLIED)).json()

        assert await standing(client, reader, twin) == {"mark": made, "starred": True}
        assert await standing(client, reader, another) == UNTOUCHED


async def test_a_postings_own_mark_comes_before_another_of_its_job(planted: Planted) -> None:
    """Two marks come to cover one job when a posting is renamed, and are taken back one by one."""
    reader = planted.person()
    one, two = planted.posting(title="Platform Engineer"), planted.posting()
    planted.score(reader, one)
    planted.score(reader, two)

    async with client_for(planted.database_url) as client:
        first = (await mark(client, reader, one, APPLIED)).json()
        second = (await mark(client, reader, two, PASSED)).json()
        planted.change(one, title="Staff Engineer")

        assert (await standing(client, reader, one))["mark"] == first
        assert (await standing(client, reader, two))["mark"] == second
        assert (await mark(client, reader, two, PASSED)).json() == second
        await undo(client, reader, two)
        assert (await standing(client, reader, two))["mark"] == first


async def test_a_posting_they_have_nothing_on_is_no_lead(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    unrated, unreadable, others = (planted.posting(title=title) for title in ("A", "B", "C"))
    planted.score(reader, unreadable, score=None, reason=None, outcome="unreadable")
    planted.score(other, others)

    async with client_for(planted.database_url) as client:
        await star(client, other, others)
        await mark(client, other, others, APPLIED)
        answers = [
            await read(client, reader, posting)
            for posting in (unrated, unreadable, others, 2**63 - 1)
        ]

    assert {(answer.status_code, answer.content) for answer in answers} == {
        (404, b'{"detail":"no such lead"}')
    }


async def test_a_mark_and_a_star_are_answered_after_the_rating_is_gone(planted: Planted) -> None:
    reader = planted.person()
    marked, starred = planted.posting(), planted.posting(title="Harbour Engineer")
    planted.keep(reader, marked, KEPT_LEAD)
    planted.score(reader, starred)

    async with client_for(planted.database_url) as client:
        await star(client, reader, starred)
        with planted.engine.begin() as connection:
            connection.execute(text("DELETE FROM scores WHERE person_id = :id"), {"id": reader.id})
        kept = await standing(client, reader, marked)

        assert (kept["mark"]["posting_id"], kept["starred"]) == (marked, False)
        assert await standing(client, reader, starred) == {"mark": None, "starred": True}


async def test_nobody_is_told_of_anothers_mark_or_star(planted: Planted) -> None:
    reader, other = planted.person(), planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    planted.score(other, posting)

    async with client_for(planted.database_url) as client:
        await star(client, other, posting)
        await mark(client, other, posting, APPLIED)

        assert await standing(client, reader, posting) == UNTOUCHED


async def test_waits_for_a_mark_the_person_is_making_and_answers_it(planted: Planted) -> None:
    """Without the wait it would answer that a mark whose reply was lost was never made."""
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        with planted.engine.begin() as marking:
            marking.execute(
                text("SELECT 1 FROM people WHERE id = :id FOR NO KEY UPDATE"), {"id": reader.id}
            )
            asking = asyncio.create_task(standing(client, reader, posting))
            finished, _ = await asyncio.wait({asking}, timeout=0.5)
            assert not finished
            marking.execute(
                text(
                    "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
                    "SELECT :person, :posting, 'passed', CAST(:lead AS jsonb)"
                ),
                {"person": reader.id, "posting": posting, "lead": json.dumps(KEPT_LEAD)},
            )
        found = await asking

    assert (found["mark"]["posting_id"], found["mark"]["kind"]) == (posting, "passed")


async def test_gives_up_waiting_for_a_change_that_does_not_end(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page has stopped listening by then, and each wait holds a connection others need."""
    monkeypatch.setattr("job_board.marks.standing.LONGEST_WAIT_SECONDS", 0.2)
    reader, other = planted.person(), planted.person()
    posting = planted.posting()
    planted.score(reader, posting)
    planted.score(other, posting)

    async with client_for(planted.database_url) as client:
        with planted.engine.begin() as changing:
            changing.execute(
                text("SELECT 1 FROM people WHERE id = :id FOR NO KEY UPDATE"), {"id": reader.id}
            )
            answer = await asyncio.wait_for(read(client, reader, posting), timeout=3)
            assert await standing(client, other, posting) == UNTOUCHED

        assert (answer.status_code, answer.json()) == (
            503,
            {"detail": "Another change of yours is still being made; try again in a moment."},
        )
        assert await standing(client, reader, posting) == UNTOUCHED


async def test_a_mark_waits_for_its_turn_past_the_limit_of_the_question(
    planted: Planted, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit is for the question alone, and not for a mark on the connection it used."""
    monkeypatch.setattr("job_board.marks.standing.LONGEST_WAIT_SECONDS", 0.2)
    reader = planted.person()
    posting = planted.posting()
    planted.score(reader, posting)

    async with client_for(planted.database_url) as client:
        assert await standing(client, reader, posting) == UNTOUCHED
        with planted.engine.begin() as changing:
            changing.execute(
                text("SELECT 1 FROM people WHERE id = :id FOR NO KEY UPDATE"), {"id": reader.id}
            )
            marking = asyncio.create_task(mark(client, reader, posting, APPLIED))
            finished, _ = await asyncio.wait({marking}, timeout=0.6)
            assert not finished
        assert (await marking).status_code == 200


def test_waits_less_than_the_page_does() -> None:
    """The page gives the question so long, its session token included."""
    clients = REPOSITORY / "frontend" / "src" / "api"
    assert "limitMs" not in (clients / "standing.ts").read_text()  # so it has the usual limit
    usual = (clients / "request.ts").read_text()
    written = re.search(r"^const USUAL_LIMIT_MS = ([\d_]+)$", usual, re.M)
    assert written is not None
    assert 0 < LONGEST_WAIT_SECONDS < int(written.group(1)) / 1000


@pytest.mark.parametrize("posting", [0, -1, 2**63, "one"])
async def test_a_posting_number_no_posting_could_have_is_refused(
    planted: Planted, posting: int | str
) -> None:
    async with client_for(planted.database_url) as client:
        assert (await read(client, planted.person(), posting)).status_code == 422


async def test_asks_for_a_sign_in(planted: Planted) -> None:
    async with client_for(planted.database_url) as client:
        answer = await client.get(f"/leads/{planted.posting()}/standing")

    assert (answer.status_code, answer.content) == (401, b'{"detail":"sign-in required"}')
