"""The resume routes with the rows that another version of the service wrote or will find.

``resumes.object_key`` is on its way out. An earlier version named the resume's
file there, and a later one drops the column, while this one may still be
running. So everything about a resume has to work both ways here, with nothing
read from the column or written to it.
"""

from collections.abc import AsyncIterator, Iterator

import pytest
from resume_service import A_PDF, A_PDF_TEXT, Service, Someone, pdf_headers, service_for
from table_rows import run

CHECKED = "Avery Example\nStaff Engineer, Example Widgets"


@pytest.fixture(params=["the column is there", "the column is dropped"])
def someone(request: pytest.FixtureRequest, module_database_url: str) -> Iterator[Someone]:
    if request.param == "the column is dropped":
        run(module_database_url, "ALTER TABLE resumes DROP COLUMN object_key")
    person = Someone(module_database_url)
    yield person
    person.remove()
    run(module_database_url, "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS object_key text")


@pytest.fixture
async def service(someone: Someone) -> AsyncIterator[Service]:
    async with service_for(someone.database_url) as running:
        yield running


async def test_a_resume_goes_through_every_route(service: Service, someone: Someone) -> None:
    await goes_through_every_route(service, someone)


async def test_nothing_is_written_to_the_column(module_database_url: str) -> None:
    person = Someone(module_database_url)
    async with service_for(module_database_url) as service:
        uploaded = await service.client.put("/resume", headers=pdf_headers(person), content=A_PDF)
        assert uploaded.status_code == 200
    assert keys(person) == [None]
    person.remove()


async def test_a_row_an_earlier_version_wrote_goes_through_every_route(
    module_database_url: str,
) -> None:
    person = Someone(module_database_url)
    async with service_for(module_database_url) as service:
        await service.client.get("/me", headers=person.headers)
        run(
            module_database_url,
            "INSERT INTO resumes (person_id, object_key, size_bytes, text_state, text) "
            "VALUES (:person, 'resumes/a.pdf', 9, 'found', 'As it was read')",
            person=person.person_id(),
        )
        read = await service.client.get("/resume", headers=person.headers)
        assert read.json()["resume"]["size_bytes"] == 9
        of_text = await service.client.get("/resume/text", headers=person.headers)
        assert of_text.json()["text"] == "As it was read"

        await goes_through_every_route(service, person)


def keys(person: Someone) -> list[str | None]:
    rows = run(
        person.database_url,
        "SELECT object_key FROM resumes WHERE person_id = :person",
        person=person.person_id(),
    )
    return [row.object_key for row in rows]


async def goes_through_every_route(service: Service, person: Someone) -> None:
    client = service.client
    uploaded = await client.put("/resume", headers=pdf_headers(person), content=A_PDF)
    assert uploaded.status_code == 200
    assert (await client.get("/resume", headers=person.headers)).json() == uploaded.json()
    read = await client.get("/resume/text", headers=person.headers)
    assert read.json()["text"] == A_PDF_TEXT
    saved = await client.put(
        "/resume/text",
        headers=person.headers,
        json={"text": CHECKED, "uploaded_at": read.json()["uploaded_at"]},
    )
    assert (saved.status_code, saved.json()["text"]) == (200, CHECKED)
    # The interview reads the same row, and here gets as far as asking for a key.
    interview = await client.post("/interview", headers=person.headers)
    assert interview.status_code == 409

    removed = await client.delete("/resume", headers=person.headers)
    assert (removed.status_code, person.rows()) == (204, [])
    assert (
        await client.put("/resume", headers=pdf_headers(person), content=A_PDF)
    ).status_code == 200
    assert (await client.delete("/me", headers=person.headers)).status_code == 204
    assert person.rows() == []
