"""What the leads and the marked jobs say of the documents beside them: whether there are any."""

import json
from collections.abc import Iterator

import httpx
import pytest
from marked_leads import mark, marks
from planted_leads import Planted, Reader, client_for
from statements_sent import statements_sent


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


async def with_documents(client: httpx.AsyncClient, reader: Reader) -> dict[int, bool]:
    answer = await client.post("/leads/search", json={}, headers=reader.headers)
    assert "PRIVATE" not in answer.text
    return {one["posting_id"]: one["keeps_documents"] for one in answer.json()["leads"]}


async def test_a_job_says_whether_there_are_documents_beside_it_and_no_more(
    planted: Planted,
) -> None:
    reader, someone = planted.person(), planted.person()
    kept, on_another_board, bare = (
        planted.posting(title=title) for title in ("Tides", "Cranes", "Locks")
    )
    for lead in (kept, on_another_board, bare):
        planted.score(reader, lead)
        planted.score(someone, lead)
    copy = planted.posting(title="Cranes", source="lever")
    for posting in (kept, kept, copy):
        planted.document(reader, posting, title="PRIVATE", about="PRIVATE", text="PRIVATE")
    expected = {kept: True, on_another_board: True, bare: False}
    async with client_for(planted.database_url) as client:
        with statements_sent(holding="job_documents") as statements:
            assert await with_documents(client, reader) == expected
        assert len(statements) == 1  # and not one for each lead
        assert await with_documents(client, someone) == dict.fromkeys(expected, False)
        for posting, there_are in expected.items():
            made = (await mark(client, reader, posting, {"kind": "applied"})).json()
            assert made["keeps_documents"] is there_are
            # They are the job's of today, and no part of the lead as it was on the day of the mark.
            assert "keeps_documents" not in made["lead"]
        marked = await marks(client, reader, "applied")
    assert {one["posting_id"]: one["keeps_documents"] for one in marked["marks"]} == expected
    assert "PRIVATE" not in json.dumps(marked)
