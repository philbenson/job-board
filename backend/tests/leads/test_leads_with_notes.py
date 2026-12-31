"""What the leads and the marked jobs say of a note, in the statement that lists them."""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from marked_leads import mark, marks
from planted_leads import Planted, Reader, client_for
from statements_sent import statements_sent
from table_rows import run

OF_A_NOTE = ("own_fit", "still_weighing", "noted")
NOT_NOTED = (None, None, False)


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


def lead(planted: Planted, reader: Reader, **posting: Any) -> int:
    made = planted.posting(**posting)
    planted.score(reader, made)
    return made


def said_of(one: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(one[name] for name in OF_A_NOTE)


async def leads(client: httpx.AsyncClient, reader: Reader) -> dict[int, tuple[Any, ...]]:
    answer = await client.post("/leads/search", json={}, headers=reader.headers)
    return {one["posting_id"]: said_of(one) for one in answer.json()["leads"]}


async def applied(client: httpx.AsyncClient, reader: Reader) -> dict[int, tuple[Any, ...]]:
    found = await marks(client, reader, "applied")
    return {one["posting_id"]: said_of(one) for one in found["marks"]}


async def test_a_job_says_its_own_fit_why_it_is_weighed_and_that_there_is_a_note(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    full, text_alone, bare = (lead(planted, reader, title=title) for title in ("A", "B", "C"))
    planted.score(someone, full)
    planted.note(reader, full, own_fit=4, still_weighing="The move.", note="A private word.")
    planted.note(reader, text_alone, note="A private word.")
    expected = {full: (4, "The move.", True), text_alone: (None, None, True), bare: NOT_NOTED}
    async with client_for(planted.database_url) as client:
        assert await leads(client, reader) == expected
        assert await leads(client, someone) == {full: NOT_NOTED}
        whole = await client.post("/leads/search", json={}, headers=reader.headers)
        for posting in expected:
            made = await mark(client, reader, posting, {"kind": "applied"})
            assert said_of(made.json()) == expected[posting]
        assert await applied(client, reader) == expected
        marked = await marks(client, reader, "applied")
    assert "A private word." not in whole.text + json.dumps(marked)


async def test_the_note_is_the_jobs_on_every_board_and_the_shown_ones_goes_first(
    planted: Planted,
) -> None:
    reader = planted.person()
    shown = lead(planted, reader)
    copies = [planted.posting(source=source) for source in ("lever", "ashby")]
    planted.note(reader, copies[0], own_fit=2)
    planted.note(reader, copies[1], own_fit=3)
    async with client_for(planted.database_url) as client:
        assert await leads(client, reader) == {shown: (2, None, True)}  # the first made
        planted.note(reader, shown, own_fit=5)
        assert await leads(client, reader) == {shown: (5, None, True)}


async def test_a_marked_job_keeps_the_own_fit_of_that_day_beside_todays(planted: Planted) -> None:
    reader = planted.person()
    posting = lead(planted, reader)
    planted.note(reader, posting, own_fit=4, still_weighing="The move.")
    async with client_for(planted.database_url) as client:
        await mark(client, reader, posting, {"kind": "applied"})
        run(
            planted.database_url,
            "UPDATE job_notes SET own_fit = 2 WHERE person_id = :id",
            id=reader.id,
        )
        [today] = (await marks(client, reader, "applied"))["marks"]
    assert (today["own_fit"], today["lead"]["own_fit"]) == (2, 4)
    # Only the fit, so that no copy of their words outlives the note.
    assert "The move." not in json.dumps(today["lead"])


async def test_a_page_asks_for_the_notes_once_and_not_once_a_job(planted: Planted) -> None:
    reader = planted.person()
    jobs = [lead(planted, reader, title=f"Engineer {number}") for number in range(4)]
    for job in jobs:
        planted.note(reader, job, own_fit=3)
    async with client_for(planted.database_url) as client:
        for job in jobs[:2]:
            await mark(client, reader, job, {"kind": "applied"})
        with statements_sent(holding="job_notes") as statements:
            assert len(await leads(client, reader)) == 2
            assert len(await applied(client, reader)) == 2
    assert len(statements) == 3  # the leads, whether any job is being weighed, and the marks
