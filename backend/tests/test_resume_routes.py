import asyncio
import logging
import secrets
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import datetime

import httpx
import pytest
from held_reader import FILLER, HeldReader
from pdf_files import pdf, resume_lines
from resume_service import (
    A_PDF,
    A_PDF_TEXT,
    Service,
    Someone,
    pdf_headers,
    service_for,
)
from settings_for_tests import make_settings
from starlette.types import Message

from job_board.app import create_app
from job_board.resumes import upload
from job_board.resumes.text_reading import ResumeTextReader
from job_board.resumes.text_rules import MAX_RESUME_PAGES, Reading
from job_board.resumes.upload import MAX_RESUME_BYTES

LARGEST = 5 * 1024 * 1024
CHUNK = 64 * 1024

SEND_A_PDF = {"detail": "Send the resume as a PDF."}
NOT_A_PDF = {"detail": "That file is not a PDF."}
SEND_THE_LENGTH = {"detail": "Send the file's length."}
TOO_LARGE = {"detail": "A resume can be at most 5 MB."}
LONGER_THAN_DECLARED = {"detail": "The file is longer than its declared length."}
ENDED_EARLY = {"detail": "The file ended before its declared length."}
TOO_SLOW = {"detail": "The file took too long to arrive."}
READING_BUSY = {"detail": "Resume reading is busy; try again in a minute"}


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


@pytest.fixture
def someone_else(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


@pytest.fixture
async def service(migrated_database_url: str) -> AsyncIterator[Service]:
    async with service_for(migrated_database_url) as running:
        yield running


@dataclass
class CountedBody:
    """A request body sent a chunk at a time, counting the chunks the service asked for.

    Given the service, it also notes, as each chunk is asked for, whether the
    request's session is in a transaction and how many pooled connections are
    checked out.
    """

    chunks: list[bytes]
    asked: int = 0
    service: Service | None = None
    seen: list[tuple[bool, int]] = field(default_factory=list)

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            self.asked += 1
            if self.service is not None:
                session = self.service.sessions[-1]
                checked_out = self.service.app.state.engine.pool.checkedout()
                self.seen.append((session.in_transaction(), checked_out))
            yield chunk


def in_chunks(body: bytes) -> list[bytes]:
    return [body[start : start + CHUNK] for start in range(0, len(body), CHUNK)]


async def test_reads_no_resume_before_the_first_upload(service: Service, someone: Someone) -> None:
    response = await service.client.get("/resume", headers=someone.headers)
    assert response.status_code == 200
    assert response.json() == {"resume": None}


async def test_an_upload_answers_what_reading_answers(service: Service, someone: Someone) -> None:
    uploaded = await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)
    read = await service.client.get("/resume", headers=someone.headers)

    assert uploaded.status_code == 200
    assert uploaded.json() == read.json()
    (row,) = someone.rows()
    saved = uploaded.json()["resume"]
    assert saved["size_bytes"] == row.size_bytes == len(A_PDF)
    assert datetime.fromisoformat(saved["uploaded_at"]) == row.uploaded_at


async def test_a_second_upload_replaces_the_row(service: Service, someone: Someone) -> None:
    second = b"%PDF-2.0\n" + secrets.token_bytes(LARGEST - 9)
    await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)
    (first_row,) = someone.rows()

    replaced = await service.client.put("/resume", headers=pdf_headers(someone), content=second)

    assert replaced.status_code == 200
    (row,) = someone.rows()
    assert row.size_bytes == LARGEST
    assert row.uploaded_at >= first_row.uploaded_at


async def test_an_upload_keeps_the_text_read_from_the_file_unchecked(
    service: Service, someone: Someone
) -> None:
    uploaded = await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)

    assert uploaded.status_code == 200
    assert uploaded.json().keys() == {"resume"}
    assert uploaded.json()["resume"].keys() == {"size_bytes", "uploaded_at"}
    assert tuple(someone.text_row()) == ("found", A_PDF_TEXT, None)


async def test_a_second_upload_reads_its_own_text_and_clears_the_check(
    service: Service, someone: Someone
) -> None:
    await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)
    someone.check_text()
    assert someone.text_row().text_checked_at is not None
    unreadable = b"%PDF-1.7\n" + secrets.token_bytes(2048) + b"\n%%EOF\n"

    replaced = await service.client.put("/resume", headers=pdf_headers(someone), content=unreadable)

    assert replaced.status_code == 200
    assert tuple(someone.text_row()) == ("failed", None, None)


@dataclass
class HeldBody:
    """A file whose first half arrives, and whose second waits for the test."""

    file: bytes = A_PDF
    halfway: asyncio.Event = field(default_factory=asyncio.Event)
    let_go: asyncio.Event = field(default_factory=asyncio.Event)

    async def __aiter__(self) -> AsyncIterator[bytes]:
        half = len(self.file) // 2
        yield self.file[:half]
        self.halfway.set()
        await self.let_go.wait()
        yield self.file[half:]


async def half_uploaded(
    service: Service, person: Someone, body: HeldBody
) -> asyncio.Task[httpx.Response]:
    """An upload under way, half of whose file is in."""
    headers = pdf_headers(person, **{"Content-Length": str(len(body.file))})
    sending = asyncio.create_task(service.client.put("/resume", headers=headers, content=body))
    async with asyncio.timeout(5):
        await body.halfway.wait()
    return sending


async def refused_unread(service: Service, person: Someone) -> bool:
    """Whether an upload is refused as busy with no byte of its file asked for."""
    body = CountedBody(in_chunks(A_PDF))
    headers = pdf_headers(person, **{"Content-Length": str(len(A_PDF))})
    answer = await service.client.put("/resume", headers=headers, content=body)
    refused = (answer.status_code, answer.json()) == (503, READING_BUSY)
    assert refused or answer.status_code == 200
    assert refused == (body.asked == 0)
    return refused


def our_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [entry.getMessage() for entry in caplog.records if entry.name.startswith("job_board")]


async def test_a_second_upload_while_a_persons_first_is_arriving_is_refused_unread(
    service: Service, someone: Someone, caplog: pytest.LogCaptureFixture
) -> None:
    await service.client.put(
        "/resume", headers=pdf_headers(someone), content=pdf(resume_lines()[4:])
    )
    before = (someone.rows(), tuple(someone.text_row()))
    body = HeldBody()
    first = await half_uploaded(service, someone, body)

    with caplog.at_level(logging.WARNING):
        assert await refused_unread(service, someone)

    assert our_lines(caplog) == ["resume refused as busy: that person has an upload under way"]
    assert (someone.rows(), tuple(someone.text_row())) == before
    body.let_go.set()
    assert (await first).status_code == 200
    assert tuple(someone.text_row()) == ("found", A_PDF_TEXT, None)
    assert not await refused_unread(service, someone)


async def test_a_second_upload_while_a_persons_first_is_being_read_is_refused_unread(
    service: Service, someone: Someone
) -> None:
    reader = HeldReader(turn_wait_seconds=0.2)
    service.app.state.resume_text_reader = reader
    first = asyncio.create_task(
        service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)
    )
    await reader.reading_begins(1)

    assert await refused_unread(service, someone)

    reader.let_go.set()
    assert (await first).status_code == 200
    assert not await refused_unread(service, someone)


async def test_a_fourth_upload_is_refused_unread_while_three_are_arriving(
    service: Service, migrated_database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    people = [Someone(migrated_database_url) for _ in range(4)]
    bodies = [HeldBody() for _ in range(3)]
    try:
        arriving = [
            await half_uploaded(service, person, body)
            for person, body in zip(people, bodies, strict=False)
        ]
        with caplog.at_level(logging.WARNING):
            assert await refused_unread(service, people[3])
        assert our_lines(caplog) == ["resume refused as busy: 3 uploads are under way"]

        for body in bodies:
            body.let_go.set()
        assert [answer.status_code for answer in await asyncio.gather(*arriving)] == [200] * 3
        assert not await refused_unread(service, people[3])
    finally:
        for person in people:
            person.remove()


async def test_a_file_that_takes_too_long_is_given_up_and_its_place_is_free_again(
    service: Service, someone: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload, "LONGEST_ARRIVAL_SECONDS", 0.2)

    answer = await (await half_uploaded(service, someone, HeldBody()))

    assert (answer.status_code, answer.json()) == (408, TOO_SLOW)
    assert answer.headers["Connection"] == "close"  # or it could go on as slowly
    assert someone.rows() == []
    assert not await refused_unread(service, someone)


async def test_the_reading_is_not_counted_in_the_time_a_file_has_to_arrive(
    service: Service, someone: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload, "LONGEST_ARRIVAL_SECONDS", 0.2)
    reader = HeldReader(takes=0.4)
    reader.let_go.set()
    service.app.state.resume_text_reader = reader

    answer = await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)

    assert answer.status_code == 200
    assert tuple(someone.text_row()) == ("found", FILLER, None)


async def test_an_upload_given_no_turn_to_be_read_changes_nothing(
    service: Service, someone: Someone, someone_else: Someone, caplog: pytest.LogCaptureFixture
) -> None:
    reader = HeldReader(turn_wait_seconds=0.2)
    service.app.state.resume_text_reader = reader
    reader.let_go.set()
    await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)
    before = (someone.rows(), tuple(someone.text_row()))
    reader.let_go.clear()
    first = asyncio.create_task(
        service.client.put("/resume", headers=pdf_headers(someone_else), content=A_PDF)
    )
    await reader.reading_begins(2)

    with caplog.at_level(logging.WARNING):
        refused = await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)

    assert (refused.status_code, refused.json()) == (503, READING_BUSY)
    assert (someone.rows(), tuple(someone.text_row())) == before
    assert our_lines(caplog) == ["resume refused as busy: no turn came within 0.2 seconds"]
    reader.let_go.set()
    assert (await first).status_code == 200


async def test_takes_the_media_type_whatever_its_case_and_parameters(
    service: Service, someone: Someone
) -> None:
    headers = pdf_headers(someone, **{"Content-Type": "Application/PDF; name=cv"})
    response = await service.client.put("/resume", headers=headers, content=A_PDF)
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("content_type", "body", "declared", "answer"),
    [
        pytest.param("text/plain", A_PDF, None, (415, SEND_A_PDF), id="another-media-type"),
        pytest.param(None, A_PDF, None, (415, SEND_A_PDF), id="no-media-type"),
        pytest.param("application/pdfx", A_PDF, None, (415, SEND_A_PDF), id="a-longer-type"),
        pytest.param("application/pdf", A_PDF, "many", (411, SEND_THE_LENGTH), id="not-a-number"),
        pytest.param("application/pdf", A_PDF, "-1", (411, SEND_THE_LENGTH), id="negative"),
        pytest.param("application/pdf", b"", "0", (415, NOT_A_PDF), id="empty"),
        pytest.param("application/pdf", b"%PD", None, (415, NOT_A_PDF), id="under-five-bytes"),
        pytest.param("application/pdf", b"GIF89a" + A_PDF, None, (415, NOT_A_PDF), id="a-gif"),
    ],
)
async def test_refuses_what_is_not_a_pdf_keeping_nothing(
    service: Service,
    someone: Someone,
    content_type: str | None,
    body: bytes,
    declared: str | None,
    answer: tuple[int, dict[str, str]],
) -> None:
    headers = dict(someone.headers)
    if content_type is not None:
        headers["Content-Type"] = content_type
    if declared is not None:
        headers["Content-Length"] = declared

    response = await service.client.put("/resume", headers=headers, content=body)

    assert (response.status_code, response.json()) == answer
    assert someone.rows() == []


async def test_refuses_a_body_without_a_declared_length(service: Service, someone: Someone) -> None:
    body = CountedBody(in_chunks(A_PDF))  # sent chunked, with no Content-Length

    response = await service.client.put("/resume", headers=pdf_headers(someone), content=body)

    assert (response.status_code, response.json()) == (411, SEND_THE_LENGTH)
    assert body.asked == 0
    assert someone.rows() == []


async def test_refuses_a_declared_length_over_5_mb_unread(
    service: Service, someone: Someone
) -> None:
    body = CountedBody(in_chunks(b"%PDF-" + bytes(LARGEST)))
    headers = pdf_headers(someone, **{"Content-Length": str(LARGEST + 5)})

    response = await service.client.put("/resume", headers=headers, content=body)

    assert (response.status_code, response.json()) == (413, TOO_LARGE)
    assert body.asked == 0
    assert someone.rows() == []


async def test_stops_reading_a_body_that_runs_past_its_declared_length(
    service: Service, someone: Someone
) -> None:
    body = CountedBody(in_chunks(b"%PDF-" + bytes(2 * LARGEST)))
    headers = pdf_headers(someone, **{"Content-Length": str(LARGEST)})

    response = await service.client.put("/resume", headers=headers, content=body)

    assert (response.status_code, response.json()) == (413, LONGER_THAN_DECLARED)
    assert body.asked == LARGEST // CHUNK + 1  # the chunk that ran past, and none after
    assert someone.rows() == []


async def test_stops_reading_at_the_first_bytes_that_are_not_a_pdf(
    service: Service, someone: Someone
) -> None:
    body = CountedBody([b"GIF", b"89a", *in_chunks(bytes(LARGEST - 6))])
    headers = pdf_headers(someone, **{"Content-Length": str(LARGEST)})

    response = await service.client.put("/resume", headers=headers, content=body)

    assert (response.status_code, response.json()) == (415, NOT_A_PDF)
    assert body.asked == 2  # five bytes are in after the second chunk
    assert someone.rows() == []


async def test_refuses_a_body_that_ends_before_its_declared_length_keeping_nothing(
    service: Service, someone: Someone
) -> None:
    # The body ends with more_body False, as a server that does not send a
    # disconnect would end it.
    body = CountedBody([A_PDF[:100]])
    headers = pdf_headers(someone, **{"Content-Length": "200"})

    response = await service.client.put("/resume", headers=headers, content=body)

    assert (response.status_code, response.json()) == (400, ENDED_EARLY)
    assert someone.rows() == []


async def test_an_unsigned_upload_is_refused_before_a_byte_of_it_is_read(service: Service) -> None:
    body = CountedBody(in_chunks(b"%PDF-" + bytes(1024 * 1024 - 5)))
    headers = {"Content-Type": "application/pdf", "Content-Length": str(1024 * 1024)}

    response = await service.client.put("/resume", headers=headers, content=body)

    assert response.status_code == 401
    assert body.asked == 0


async def test_a_client_that_goes_away_mid_upload_leaves_nothing_and_frees_its_place(
    service: Service, someone: Someone
) -> None:
    await service.client.get("/resume", headers=someone.headers)  # adds the person
    arriving: list[Message] = [
        {"type": "http.request", "body": A_PDF[:100], "more_body": True},
        {"type": "http.disconnect"},
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return arriving.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    headers = pdf_headers(someone, **{"Content-Length": str(len(A_PDF))})
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "PUT",
        "scheme": "http",
        "path": "/resume",
        "raw_path": b"/resume",
        "root_path": "",
        "query_string": b"",
        "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
        "server": ("test", 80),
        "client": ("127.0.0.1", 50000),
        "state": {},
    }
    await service.app(scope, receive, send)

    assert sent[0]["status"] == 400
    assert someone.rows() == []
    assert not await refused_unread(service, someone)


@dataclass
class WatchedReader(ResumeTextReader):
    """The service's text reader, noting the request's database state as it is asked to read."""

    service: Service | None = None
    seen: list[tuple[bool, int]] = field(default_factory=list)

    async def read(self, file: bytes | bytearray) -> Reading:
        assert self.service is not None
        checked_out = self.service.app.state.engine.pool.checkedout()
        self.seen.append((self.service.sessions[-1].in_transaction(), checked_out))
        return await super().read(file)


async def test_holds_no_database_transaction_or_connection_while_the_text_is_read(
    service: Service, someone: Someone
) -> None:
    reader = WatchedReader(service=service)
    service.app.state.resume_text_reader = reader

    uploaded = await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)

    assert uploaded.status_code == 200
    assert reader.seen == [(False, 0)]


async def test_holds_no_database_transaction_or_connection_while_the_file_arrives(
    service: Service, someone: Someone
) -> None:
    file = b"%PDF-" + bytes(3 * CHUNK - 5)
    body = CountedBody(in_chunks(file), service=service)
    headers = pdf_headers(someone, **{"Content-Length": str(len(file))})

    response = await service.client.put("/resume", headers=headers, content=body)

    assert response.status_code == 200
    assert body.seen == [(False, 0)] * 3


async def test_removes_the_row(service: Service, someone: Someone) -> None:
    await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)

    removed = await service.client.delete("/resume", headers=someone.headers)
    read = await service.client.get("/resume", headers=someone.headers)

    assert removed.status_code == 204
    assert removed.content == b""
    assert read.json() == {"resume": None}
    assert someone.rows() == []


async def test_removing_when_there_is_nothing_answers_204(
    service: Service, someone: Someone
) -> None:
    removed = await service.client.delete("/resume", headers=someone.headers)
    assert removed.status_code == 204


async def test_a_person_can_neither_read_nor_remove_another_persons_resume(
    service: Service, someone: Someone, someone_else: Someone
) -> None:
    await service.client.put("/resume", headers=pdf_headers(someone), content=A_PDF)

    read = await service.client.get("/resume", headers=someone_else.headers)
    removed = await service.client.delete("/resume", headers=someone_else.headers)

    assert read.json() == {"resume": None}
    assert removed.status_code == 204
    assert len(someone.rows()) == 1


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
async def test_every_route_needs_a_signed_in_person(method: str, service: Service) -> None:
    response = await service.client.request(
        method, "/resume", headers={"Content-Type": "application/pdf"}, content=A_PDF
    )
    assert response.status_code == 401


def test_the_description_declares_each_answer_and_the_file_as_the_body() -> None:
    description = create_app(make_settings()).openapi()
    route = description["paths"]["/resume"]
    schemas = description["components"]["schemas"]

    assert set(route) == {"get", "put", "delete"}
    assert set(route["get"]["responses"]) == {"200", "401"}
    assert set(route["put"]["responses"]) == {
        "200",
        "400",
        "401",
        "408",
        "409",
        "411",
        "413",
        "415",
        "503",
    }
    assert route["put"]["responses"]["503"]["description"] == "Reading resumes is busy"
    assert set(route["delete"]["responses"]) == {"204", "401"}
    assert route["put"]["requestBody"] == {
        "required": True,
        "content": {
            "application/pdf": {
                "schema": {"type": "string", "format": "binary", "maxLength": MAX_RESUME_BYTES}
            }
        },
        # The page says or keeps to these itself.
        "x-longest-arrival-seconds": upload.LONGEST_ARRIVAL_SECONDS,
        "x-most-pages-read": MAX_RESUME_PAGES,
    }
    for status in ("400", "408", "409", "411", "413", "415", "503"):
        refusal = route["put"]["responses"][status]["content"]["application/json"]["schema"]
        body = "ResumeReadingBusy" if status == "503" else "Refused"
        assert refusal == {"$ref": f"#/components/schemas/{body}"}
    assert schemas["Resume"]["required"] == ["resume"]
    assert schemas["SavedResume"]["required"] == ["size_bytes", "uploaded_at"]
