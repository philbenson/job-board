"""A request that reaches the database just as its person's data is deleted.

The deletion is held open on another connection, so each request finds its
person, comes to its write and waits; then the deletion commits.
"""

import asyncio
import secrets
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from planted_leads import Planted, Reader
from settings_for_tests import make_settings
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from waiting_sessions import another_connection, until_waiting

from job_board.app import create_app
from job_board.briefs.routes import REFUSALS as BRIEF_REFUSALS
from job_board.briefs.routes import brief_model_factory
from job_board.interview.routes import interview_model_factory
from job_board.job_notes.document import DocumentToWrite
from job_board.job_notes.note import JobNote
from job_board.model_key.check import get_key_checker
from job_board.questions.routes import NO_WORKING_KEY, question_model_factory
from job_board.tailoring.routes import REFUSALS as RESUME_REFUSALS
from job_board.tailoring.routes import tailoring_model_factory
from job_board.web.recognized_refusals import NO_SUCH_LEAD, NO_SUCH_MARK
from job_board.web.writes_after_deletion import NOT_SAVED

WEIGHTS = {"fit": 40, "newness": 30, "pay": 20, "place": 10}
AN_UPDATE = {"happened_on": "2026-10-01", "stage": "heard-back", "note": None}
A_NOTE = {**dict.fromkeys(JobNote.model_fields), "note": "Ask about the tide."}
A_DOCUMENT = {**dict.fromkeys(DocumentToWrite.model_fields), "kind": "notes"} | {
    "title": "Tides",
    "text": "High at six.",
}
A_LINK = {"address": "https://boards.greenhouse.io/quillfeather/jobs/4001"}
A_KEY = {"provider": "anthropic", "key": f"sk-ant-api03-{secrets.token_urlsafe(48)}"}

type Sent = tuple[str, str, dict[str, Any] | None]

LATE: dict[str, Sent] = {
    "own job": ("POST", "/own-jobs", {"title": "Harbour Engineer", "company": "Quillfeather"}),
    "weights": ("PUT", "/lead-weights", WEIGHTS),
    "profile": ("PUT", "/profile/own-rules", {"rules": ["No travel"]}),
    "filter words": ("PUT", "/filters/words", {"words": ["intern"]}),
    "link": ("POST", "/links", A_LINK),
    "model key": ("PUT", "/model-key", A_KEY),
    "interview": ("POST", "/interview", None),
}
# Each waits its turn at the person's row, then looks for what it is about and finds nothing.
FOUND_GONE: dict[str, tuple[Sent, int, str]] = {
    "mark": (("PUT", "/marks/{posting}", {"kind": "applied"}), 404, NO_SUCH_LEAD),
    "star": (("PUT", "/stars/{posting}", None), 404, NO_SUCH_LEAD),
    "note": (("PUT", "/leads/{posting}/note", A_NOTE), 404, NO_SUCH_LEAD),
    "document": (("POST", "/leads/{posting}/documents", A_DOCUMENT), 404, NO_SUCH_LEAD),
    "update": (("POST", "/marks/{posting}/updates", AN_UPDATE), 404, NO_SUCH_MARK),
    # What the page asks when the answer to a change of a lead was lost.
    "standing": (("GET", "/leads/{posting}/standing", None), 404, NO_SUCH_LEAD),
    "question": (("POST", "/questions", {"question": "Which first?"}), 409, NO_WORKING_KEY),
    "brief": (("POST", "/leads/{posting}/brief", None), 409, BRIEF_REFUSALS.no_working_key),
    "resume": (("POST", "/leads/{posting}/resume", None), 409, RESUME_REFUSALS.no_working_key),
}
# Each looks for a row of the person's before it writes, so it finds none for a person who is gone,
# as the mark, the star, the note, the document and the update above do.
LOOK_FIRST = {
    "/interview/answer",
    "/interview/retry",
    "/leads/{posting_id}/documents",
    "/leads/{posting_id}/documents/{document_id}",
    "/leads/{posting_id}/note",
    "/marks/{posting_id}",
    "/marks/{posting_id}/updates",
    "/marks/{posting_id}/updates/{update_id}",
    "/resume/text",
    "/stars/{posting_id}",
}
ONLY_READ = {"/filters/words/preview", "/leads/search"}


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    planted = Planted(migrated_database_url)
    yield planted
    planted.remove()


@pytest.fixture
async def client(migrated_database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings(database_url=migrated_database_url))

    async def accepts(key: str) -> str:
        return "accepted"

    def no_model(key: str) -> None:
        raise AssertionError("no model may be asked for a person who is gone")

    app.dependency_overrides[get_key_checker] = lambda: accepts
    app.dependency_overrides[interview_model_factory] = lambda: no_model
    app.dependency_overrides[question_model_factory] = lambda: no_model
    app.dependency_overrides[brief_model_factory] = lambda: no_model
    app.dependency_overrides[tailoring_model_factory] = lambda: no_model
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.fixture
def lead(planted: Planted) -> tuple[Reader, int]:
    """A person with one lead, and what each run that asks a model needs before it starts."""
    reader, posting = planted.person(), planted.posting()
    planted.score(reader, posting)
    with planted.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at) "
                "VALUES (:person, 'anthropic', 'sealed', 'abcd', now())"
            ),
            {"person": reader.id},
        )
        connection.execute(
            text(
                "INSERT INTO resumes (person_id, size_bytes, text_state, text, text_checked_at) "
                "VALUES (:person, 9, 'found', 'Text', now())"
            ),
            {"person": reader.id},
        )
    return reader, posting


async def sent_as_it_goes(
    client: httpx.AsyncClient, lead: tuple[Reader, int], sent: Sent, database_url: str, gone: str
) -> httpx.Response:
    """The answer to one request that came to its write while ``gone`` was being deleted."""
    reader, posting = lead
    method, path, body = sent
    with another_connection(database_url) as deleting:
        deleting.execute(
            text(f"DELETE FROM {gone} WHERE id = :id"),
            {"id": reader.id if gone == "people" else posting},
        )
        answer = asyncio.create_task(
            client.request(method, path.format(posting=posting), headers=reader.headers, json=body)
        )
        await until_waiting(database_url, deleting)
        deleting.commit()
        return await answer


def has_come_back(database_url: str, lead: tuple[Reader, int]) -> bool:
    """Whether anyone has a row made after this person's, as a new one of theirs would be."""
    with another_connection(database_url) as looking:
        newest = text("SELECT count(*) FROM people WHERE id > :id")
        return bool(looking.execute(newest, {"id": lead[0].id}).scalar_one())


@pytest.mark.parametrize("sent", LATE.values(), ids=LATE)
async def test_a_late_save_is_answered_that_nothing_was_saved(
    client: httpx.AsyncClient, lead: tuple[Reader, int], migrated_database_url: str, sent: Sent
) -> None:
    answer = await sent_as_it_goes(client, lead, sent, migrated_database_url, "people")
    assert (answer.status_code, answer.json()) == (409, {"detail": NOT_SAVED})
    assert not has_come_back(migrated_database_url, lead)


def test_every_route_that_can_answer_so_says_it() -> None:
    declared = {
        path: route["responses"].get("409")
        for path, routes in create_app(make_settings()).openapi()["paths"].items()
        for method, route in routes.items()
        if method in ("put", "post") and "security" in route
    }
    says = {
        path: answer
        for path, answer in declared.items()
        if answer is not None and "data was deleted" in answer["description"]
    }
    assert declared.keys() - says.keys() == LOOK_FIRST | ONLY_READ
    refused = {"$ref": "#/components/schemas/Refused"}
    for path, answer in says.items():
        schema = answer["content"]["application/json"]["schema"]
        assert refused in schema.get("anyOf", [schema]), path


@pytest.mark.parametrize(("sent", "status", "detail"), FOUND_GONE.values(), ids=FOUND_GONE)
async def test_a_late_request_finds_what_it_needs_gone(
    client: httpx.AsyncClient,
    lead: tuple[Reader, int],
    migrated_database_url: str,
    sent: Sent,
    status: int,
    detail: str,
) -> None:
    answer = await sent_as_it_goes(client, lead, sent, migrated_database_url, "people")
    assert (answer.status_code, answer.json()) == (status, {"detail": detail})
    assert not has_come_back(migrated_database_url, lead)


async def test_a_row_that_names_something_else_gone_is_still_a_fault(
    client: httpx.AsyncClient, lead: tuple[Reader, int], migrated_database_url: str
) -> None:
    # A route that deletes a posting holds the person's row, so none does it while the star is on
    # its way. This stands for any fault of the service's own.
    star, _, _ = FOUND_GONE["star"]
    with pytest.raises(IntegrityError, match="fk_lead_stars_posting_id"):
        await sent_as_it_goes(client, lead, star, migrated_database_url, "postings")
