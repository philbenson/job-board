"""The requests that read, add, replace and remove the documents a person keeps beside a job."""

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from planted_leads import Planted, Reader, client_for
from sqlalchemy import text
from statements_sent import statements_sent
from table_rows import run
from waiting_sessions import another_connection, until_waiting

from job_board.job_notes.document_keeping import MOST_OF_A_PERSON, MOST_ON_A_JOB
from job_board.job_notes.document_routes import (
    NO_SUCH_DOCUMENT,
    TOO_MANY_IN_ALL,
    TOO_MANY_ON_THE_JOB,
)
from job_board.table_codes import DOCUMENT_KINDS
from job_board.web.recognized_refusals import NO_SUCH_LEAD

LETTER: dict[str, Any] = {
    "kind": "cover-letter",
    "title": "Letter to the harbour",
    "about": "A draft, not sent.",
    "written_on": "2026-10-02",
    "text": "Dear harbour,\n\n\tI repair cranes.",
}
BARE: dict[str, Any] = {
    "kind": "notes",
    "title": "Tides",
    "about": None,
    "written_on": None,
    "text": "High at six.",
}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


def a_lead(planted: Planted, reader: Reader, **posting: Any) -> int:
    made = planted.posting(**posting)
    planted.score(reader, made)
    return made


async def read(client: httpx.AsyncClient, reader: Reader, posting: int) -> httpx.Response:
    return await client.get(f"/leads/{posting}/documents", headers=reader.headers)


async def add(
    client: httpx.AsyncClient, reader: Reader, posting: int, **said: Any
) -> httpx.Response:
    return await client.post(
        f"/leads/{posting}/documents", json={**BARE, **said}, headers=reader.headers
    )


async def replace(
    client: httpx.AsyncClient, reader: Reader, posting: int, document: int, **said: Any
) -> httpx.Response:
    return await client.put(
        f"/leads/{posting}/documents/{document}", json={**BARE, **said}, headers=reader.headers
    )


async def remove(
    client: httpx.AsyncClient, reader: Reader, posting: int, document: int
) -> httpx.Response:
    return await client.delete(f"/leads/{posting}/documents/{document}", headers=reader.headers)


async def titles(client: httpx.AsyncClient, reader: Reader, posting: int) -> list[str]:
    answer = await read(client, reader, posting)
    assert answer.status_code == 200, answer.text
    return [one["title"] for one in answer.json()]


async def test_a_document_is_read_as_it_was_added(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        before = await read(client, reader, lead)
        letter = await add(client, reader, lead, **LETTER)
        bare = await add(client, reader, lead)
        after = await read(client, reader, lead)
    assert (before.status_code, before.json()) == (200, [])
    assert (letter.status_code, bare.status_code) == (201, 201)
    assert letter.json() == {**LETTER, "id": letter.json()["id"]}
    assert bare.json() == {**BARE, "id": bare.json()["id"]}
    assert (after.status_code, after.json()) == (200, [letter.json(), bare.json()])


async def test_they_come_by_kind_and_then_the_latest_written_first(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        for kind in sorted(DOCUMENT_KINDS):
            await add(client, reader, lead, kind=kind, title=kind)
        assert await titles(client, reader, lead) == list(DOCUMENT_KINDS)

        other = a_lead(planted, reader, title="Tide Engineer")
        for title, day in (
            ("no day", None),
            ("old", "2026-10-01"),
            ("new", "2026-10-03"),
            ("no day, added later", None),
        ):
            await add(client, reader, other, title=title, written_on=day)
        assert await titles(client, reader, other) == [
            "new",
            "old",
            "no day, added later",
            "no day",
        ]


async def test_one_is_replaced_whole_or_removed_and_the_others_stay(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        letter = (await add(client, reader, lead, **LETTER)).json()
        other = (await add(client, reader, lead, title="Another")).json()
        replaced = await replace(client, reader, lead, letter["id"], title="Cranes")
        expected = {**BARE, "title": "Cranes", "id": letter["id"]}
        assert (replaced.status_code, replaced.json()) == (200, expected)
        assert (await read(client, reader, lead)).json() == [other, expected]

        gone = await remove(client, reader, lead, letter["id"])
        assert (gone.status_code, gone.content) == (204, b"")
        assert (await read(client, reader, lead)).json() == [other]


async def test_what_is_left_out_is_refused_and_not_emptied(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        there = (await add(client, reader, lead, **LETTER)).json()
        address = f"/leads/{lead}/documents/{there['id']}"
        for name in LETTER:
            without = {other: said for other, said in LETTER.items() if other != name}
            answer = await client.put(address, json=without, headers=reader.headers)
            assert answer.status_code == 422, name
        assert (await read(client, reader, lead)).json() == [there]


async def test_each_text_is_kept_as_every_other_that_people_write(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        added = await add(
            client,
            reader,
            lead,
            title="  Cafe\u0301\u200b ",
            about=" \n\u200b",
            text="  <b>Cafe\u0301</b> by the pier.\r\nAsk\rthere.\n ",
        )
    said = added.json()
    assert (said["title"], said["about"]) == ("Caf\u00e9", None)
    assert said["text"] == "<b>Caf\u00e9</b> by the pier.\nAsk\nthere."


async def test_as_much_as_a_document_may_hold_is_kept_whole(planted: Planted) -> None:
    """In letters of four bytes each, which the limit on a request's body has to let through."""
    reader = planted.person()
    lead = a_lead(planted, reader)
    most = {"title": "\U0001f6a2" * 300, "about": "\U0001f6a2" * 1_000}
    async with client_for(planted.database_url) as client:
        added = await add(client, reader, lead, **most, text="\U0001f6a2" * 60_000)
        assert added.status_code == 201, added.text
        [kept] = (await read(client, reader, lead)).json()
    assert kept == {**BARE, **most, "text": "\U0001f6a2" * 60_000, "id": kept["id"]}


SECRET = "s3cret-word"
WRONG: dict[str, tuple[dict[str, Any], str]] = {
    "a kind there is not": ({"kind": SECRET}, "Input should be 'resume', 'cover-letter'"),
    "no title": ({"title": " "}, "A title cannot be blank"),
    "a long title": ({"title": SECRET + "a" * 300}, "A title can be at most 300 characters"),
    "a title over two lines": ({"title": f"{SECRET}\nb"}, "A title cannot contain"),
    "much about it": (
        {"about": SECRET + "a" * 1_000},
        "A description can be at most 1000 characters",
    ),
    "no text": ({"text": "\n\u200b"}, "A document cannot be blank"),
    "a long text": (
        {"text": SECRET + "a" * 60_000},
        "A document can be at most 60000 characters",
    ),
    "a text with a bell": ({"text": f"{SECRET}\a"}, "A document cannot contain control characters"),
    "a day to come": ({"written_on": "2099-01-01"}, "The day cannot be after today"),
    "a year typed short": ({"written_on": "0202-10-01"}, "The day cannot be before January 1"),
    "a file": ({"file": SECRET}, "Extra inputs are not permitted"),
}


@pytest.mark.parametrize(("said", "refusal"), WRONG.values(), ids=WRONG)
async def test_what_is_wrong_is_refused_and_not_repeated(
    planted: Planted, said: dict[str, Any], refusal: str, caplog: pytest.LogCaptureFixture
) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    kept = planted.document(reader, lead)
    async with client_for(planted.database_url) as client:
        for answer in (
            await add(client, reader, lead, **said),
            await replace(client, reader, lead, kept, **said),
        ):
            assert answer.status_code == 422
            assert refusal in answer.text
            assert SECRET not in answer.text + caplog.text
        assert await titles(client, reader, lead) == ["Tides"]


async def test_a_document_covers_the_job_on_every_board_for_its_own_person(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    lead = a_lead(planted, reader)
    planted.score(someone, lead)
    twin = planted.posting(source="lever")
    async with client_for(planted.database_url) as client:
        kept = (await add(client, reader, twin)).json()
        assert await titles(client, reader, lead) == ["Tides"]
        assert await titles(client, someone, lead) == []
        assert (await replace(client, reader, lead, kept["id"], title="Cranes")).status_code == 200
        assert await titles(client, reader, twin) == ["Cranes"]
        assert (await remove(client, reader, lead, kept["id"])).status_code == 204
        assert await titles(client, reader, twin) == []


async def test_no_more_are_added_to_a_job_than_it_can_hold(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    twin = a_lead(planted, reader, source="lever")
    last = planted.document(reader, twin)
    for _ in range(MOST_ON_A_JOB - 1):
        planted.document(reader, lead)
    async with client_for(planted.database_url) as client:
        refused = await add(client, reader, twin)
        assert (refused.status_code, refused.json()) == (409, {"detail": TOO_MANY_ON_THE_JOB})
        assert len(await titles(client, reader, lead)) == MOST_ON_A_JOB
        # One that is there can still be corrected, and another job has room of its own.
        assert (await replace(client, reader, lead, last, title="Cranes")).status_code == 200
        elsewhere = a_lead(planted, reader, title="Tide Engineer")
        assert (await add(client, reader, elsewhere)).status_code == 201
        await remove(client, reader, lead, last)
        assert (await add(client, reader, lead)).status_code == 201


async def test_adding_one_reads_no_text_of_those_that_are_there(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    planted.document(reader, lead)
    async with client_for(planted.database_url) as client:
        with statements_sent("job_documents.text") as sent:
            assert (await add(client, reader, lead)).status_code == 201
            assert [one.statement for one in sent] == []
            await titles(client, reader, lead)
            assert len(sent) == 1


async def test_no_more_are_added_for_a_person_than_they_can_keep(planted: Planted) -> None:
    reader, someone = planted.person(), planted.person()
    full, lead = a_lead(planted, reader, title="Tide Engineer"), a_lead(planted, reader)
    planted.score(someone, lead)
    run(
        planted.database_url,
        "INSERT INTO job_documents (person_id, posting_id, kind, title, text) "
        "SELECT :person, :posting, 'notes', 'Tides', 'High.' FROM generate_series(1, :many)",
        person=reader.id,
        posting=full,
        many=MOST_OF_A_PERSON,
    )
    async with client_for(planted.database_url) as client:
        refused = await add(client, reader, lead)
        assert (refused.status_code, refused.json()) == (409, {"detail": TOO_MANY_IN_ALL})
        assert await titles(client, reader, lead) == []
        assert (await add(client, someone, lead)).status_code == 201


async def test_two_added_at_once_do_not_pass_the_limit(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    for _ in range(MOST_ON_A_JOB - 1):
        planted.document(reader, lead)
    async with client_for(planted.database_url) as client:
        with another_connection(planted.database_url) as other:
            other.execute(
                text("SELECT 1 FROM people WHERE id = :person FOR NO KEY UPDATE"),
                {"person": reader.id},
            )
            other.execute(
                text(
                    "INSERT INTO job_documents (person_id, posting_id, kind, title, text) "
                    "VALUES (:person, :posting, 'notes', 'First', 'One.')"
                ),
                {"person": reader.id, "posting": lead},
            )
            adding = asyncio.create_task(add(client, reader, lead, title="Second"))
            await until_waiting(planted.database_url, other)
            other.commit()
            answer = await adding
        assert (answer.status_code, answer.json()) == (409, {"detail": TOO_MANY_ON_THE_JOB})


async def test_documents_can_be_read_and_changed_once_nothing_else_makes_the_job_theirs(
    planted: Planted,
) -> None:
    """As a note can."""
    reader = planted.person()
    lead = a_lead(planted, reader)
    async with client_for(planted.database_url) as client:
        kept = (await add(client, reader, lead)).json()["id"]
        run(planted.database_url, "DELETE FROM scores WHERE person_id = :id", id=reader.id)
        assert await titles(client, reader, lead) == ["Tides"]
        assert (await replace(client, reader, lead, kept, title="Cranes")).status_code == 200
        assert (await remove(client, reader, lead, kept)).status_code == 204
        for answer in (await read(client, reader, lead), await add(client, reader, lead)):
            assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_LEAD})


async def test_a_job_that_is_not_theirs_answers_as_one_that_is_not_there(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    unrated, theirs = planted.posting(title="Unrated"), planted.posting(owner=someone)
    kept = planted.document(someone, theirs)
    async with client_for(planted.database_url) as client:
        for posting in (unrated, theirs, 2**62):
            for answer in (await read(client, reader, posting), await add(client, reader, posting)):
                assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_LEAD})
            for answer in (
                await replace(client, reader, posting, kept),
                await remove(client, reader, posting, kept),
            ):
                assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_DOCUMENT})
        assert await titles(client, someone, theirs) == ["Tides"]


async def test_a_document_is_reached_from_its_own_job_and_by_its_own_person_alone(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    lead, other = a_lead(planted, reader), a_lead(planted, reader, title="Tide Engineer")
    planted.score(someone, lead)
    mine, others = planted.document(reader, lead), planted.document(someone, lead)
    async with client_for(planted.database_url) as client:
        for posting, document in ((other, mine), (lead, others), (lead, 2**62)):
            for answer in (
                await replace(client, reader, posting, document, title="Changed"),
                await remove(client, reader, posting, document),
            ):
                assert (answer.status_code, answer.json()) == (404, {"detail": NO_SUCH_DOCUMENT})
        assert await titles(client, reader, lead) == ["Tides"]
        assert await titles(client, someone, lead) == ["Tides"]


async def test_documents_beside_a_job_that_a_person_added_go_with_it(planted: Planted) -> None:
    reader = planted.person()
    own = planted.posting(owner=reader)
    async with client_for(planted.database_url) as client:
        await add(client, reader, own)
        assert await titles(client, reader, own) == ["Tides"]
        gone = await client.delete(f"/own-jobs/{own}", headers=reader.headers)
        assert gone.status_code == 204
    left = run(
        planted.database_url, "SELECT 1 FROM job_documents WHERE person_id = :id", id=reader.id
    )
    assert left == []


async def test_nobody_reads_or_writes_a_document_without_signing_in(planted: Planted) -> None:
    reader = planted.person()
    lead = a_lead(planted, reader)
    address = f"/leads/{lead}/documents/{planted.document(reader, lead)}"
    async with client_for(planted.database_url) as client:
        answers = [
            await client.get(f"/leads/{lead}/documents"),
            await client.post(f"/leads/{lead}/documents", json=BARE),
            await client.put(address, json=BARE),
            await client.delete(address),
        ]
    assert {answer.status_code for answer in answers} == {401}
