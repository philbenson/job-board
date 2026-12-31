"""The service with a scripted interviewer, and people who are ready for an interview.

``Service.settled`` waits for the runs that the service started, which go on after their
request was answered.
"""

import base64
import json
import secrets
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langchain_core.messages import AIMessage, BaseMessage
from profile_requests import Someone
from scripted_model import Hold, Openings, ScriptedModel, scripted
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY, make_settings
from table_rows import run

from job_board.app import create_app
from job_board.interview.claims import STALE_AFTER
from job_board.interview.routes import interview_model_factory
from job_board.model_key.sealing import seal
from job_board.model_runs.tasks import ModelRuns

SERVICE_KEY = base64.urlsafe_b64decode(MODEL_KEY_ENCRYPTION_KEY)
KEY = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
# Sentinels: neither may reach a log line.
RESUME_SENTINEL = "resume-sentinel-5f0c"
REPLY_SENTINEL = "reply-sentinel-3d7a"
RESUME = f"Staff engineer at Example Co since 2019, writing Python and Go. {RESUME_SENTINEL}"
FIRST_QUESTION = "Your resume shows staff work in Python and Go. Which titles are you after?"
NEXT_QUESTION = "Saved. Where will you work?"
ANSWER = "Staff or principal engineer, and without Kubernetes."
GAPS = {"apply_with": ["Kubernetes"], "trade_offs": []}
SAVER_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


@dataclass
class Service:
    app: FastAPI
    client: httpx.AsyncClient
    model: ScriptedModel
    keys: list[str]  # the key each run opened its model on

    def script(self, *replies: AIMessage | BaseException | Hold) -> None:
        self.model.script.extend(replies)

    async def settled(self) -> None:
        runs: ModelRuns = self.app.state.model_runs
        await runs.settle()


@asynccontextmanager
async def interview_service(
    database_url: str, *, grace_seconds: float | None = None
) -> AsyncIterator[Service]:
    app = create_app(make_settings(database_url=database_url))
    model = scripted()
    keys: list[str] = []
    openings = Openings()

    def built_on(key: str) -> AbstractAsyncContextManager[ScriptedModel]:
        keys.append(key)
        return openings.of(model)

    app.dependency_overrides[interview_model_factory] = lambda: built_on
    if grace_seconds is not None:
        app.state.model_runs = ModelRuns(grace_seconds=grace_seconds)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield Service(app, client, model, keys)
    # Or the process would keep the run's connection for as long as it lives.
    assert openings.still_open == 0


@pytest.fixture
async def service(migrated_database_url: str) -> AsyncIterator[Service]:
    async with interview_service(migrated_database_url) as service:
        yield service


def signed_up(database_url: str) -> Iterator[Someone]:
    who = Someone(database_url)
    run(database_url, "INSERT INTO people (clerk_user_id) VALUES (:user)", user=who.clerk_user_id)
    yield who
    who.remove()  # the interview, its steps, the key and the resume go with the person


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    yield from signed_up(migrated_database_url)


@pytest.fixture
def someone_else(migrated_database_url: str) -> Iterator[Someone]:
    yield from signed_up(migrated_database_url)


def save_key(
    who: Someone,
    *,
    failure: str | None = None,
    sealed: bytes | None = None,
    provider: str = "anthropic",
) -> None:
    person = who.person_id()
    run(
        who.database_url,
        "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at, failure, "
        "failed_at) VALUES (:person, :provider, :sealed, :last_four, now(), "
        "CAST(:failure AS text), CASE WHEN CAST(:failure AS text) IS NOT NULL THEN now() END)",
        person=person,
        provider=provider,
        sealed=sealed or seal(KEY, person, provider, service_key=SERVICE_KEY),
        last_four=KEY[-4:],
        failure=failure,
    )


def save_resume_text(who: Someone, *, text: str = RESUME, checked: bool = True) -> None:
    run(
        who.database_url,
        "INSERT INTO resumes (person_id, size_bytes, text_state, text, text_checked_at)"
        " VALUES (:person, 9, 'found', :text, "
        "CASE WHEN CAST(:checked AS boolean) THEN now() END)",
        person=who.person_id(),
        text=text,
        checked=checked,
    )


@pytest.fixture
def ready(someone: Someone) -> Someone:
    """Gives the person a working key and a checked resume text."""
    save_key(someone)
    save_resume_text(someone)
    return someone


async def read(service: Service, who: Someone) -> dict[str, Any]:
    response = await service.client.get("/interview", headers=who.headers)
    assert response.status_code == 200
    interview: dict[str, Any] = response.json()
    return interview


async def start(service: Service, who: Someone) -> httpx.Response:
    return await service.client.post("/interview", headers=who.headers)


async def answer(
    service: Service, who: Someone, text: str, step: str | None = None
) -> httpx.Response:
    """Answers the question of ``step``, or else the one the interview waits on now."""
    if step is None:
        step = (await read(service, who))["step"] or "no step"
    # Escaped to ASCII, so that half of a surrogate pair can be sent at all.
    headers = {**who.headers, "Content-Type": "application/json"}
    return await service.client.post(
        "/interview/answer", headers=headers, content=json.dumps({"text": text, "step": step})
    )


async def retry(service: Service, who: Someone) -> httpx.Response:
    return await service.client.post("/interview/retry", headers=who.headers)


async def delete(service: Service, who: Someone) -> httpx.Response:
    return await service.client.delete("/interview", headers=who.headers)


async def waiting_on_the_first_question(service: Service, who: Someone) -> None:
    service.script(AIMessage(FIRST_QUESTION))
    assert (await start(service, who)).status_code == 202
    await service.settled()


def said(kind: str, text: str) -> dict[str, str]:
    return {"kind": kind, "text": text}


def saved(section: str) -> dict[str, str]:
    return {"kind": "saved", "section": section}


def interview_row(who: Someone) -> Any:
    rows = run(
        who.database_url,
        "SELECT thread_id, run_id, running_since, failure FROM interviews WHERE person_id = :p",
        p=who.person_id(),
    )
    return rows[0] if rows else None


def key_failure(who: Someone) -> Any:
    (row,) = run(
        who.database_url,
        "SELECT failure FROM model_keys WHERE person_id = :person",
        person=who.person_id(),
    )
    return row.failure


def saver_rows(database_url: str, thread_id: str) -> int:
    return sum(
        run(database_url, f"SELECT count(*) FROM {table} WHERE thread_id = :t", t=thread_id)[0][0]
        for table in SAVER_TABLES
    )


def steps_kept(who: Someone) -> int:
    thread_id = interview_row(who).thread_id
    rows = run(
        who.database_url, "SELECT count(*) FROM checkpoints WHERE thread_id = :t", t=thread_id
    )
    count: int = rows[0][0]
    return count


def last_step(who: Someone) -> str:
    rows = run(
        who.database_url,
        "SELECT max(checkpoint_id) AS step FROM checkpoints WHERE thread_id = :t",
        t=interview_row(who).thread_id,
    )
    step: str = rows[0].step
    return step


class Passes:
    """Jobs people passed on, their postings gone after the test."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.board = f"board-{secrets.token_hex(6)}"

    def add(
        self,
        who: Someone,
        title: str,
        reason: str | None,
        *,
        hours_ago: int = 0,
        happened_on: date | None = None,
    ) -> None:
        [posting] = run(
            self.database_url,
            "INSERT INTO postings (source, board, external_id, title, url, first_seen_at, "
            "last_seen_at) VALUES ('greenhouse', :board, :external, :title, "
            "'https://jobs.example.com/1', now(), now()) RETURNING id",
            board=self.board,
            external=secrets.token_hex(8),
            title=title,
        )
        run(
            self.database_url,
            "INSERT INTO lead_marks (person_id, posting_id, kind, reason, lead, marked_at, "
            "happened_on) VALUES (:person, :posting, 'passed', :reason, CAST(:lead AS jsonb), "
            "now() - make_interval(hours => :hours_ago), :happened_on)",
            person=who.person_id(),
            posting=posting.id,
            reason=reason,
            lead=json.dumps({"title": title, "company": "Example Co"}),
            hours_ago=hours_ago,
            happened_on=happened_on,
        )

    def remove(self) -> None:
        theirs = "SELECT id FROM postings WHERE board = :board"
        run(
            self.database_url,
            f"DELETE FROM lead_marks WHERE posting_id IN ({theirs})",
            board=self.board,
        )
        run(self.database_url, "DELETE FROM postings WHERE board = :board", board=self.board)


@pytest.fixture
def passed_on(migrated_database_url: str) -> Iterator[Passes]:
    passed = Passes(migrated_database_url)
    yield passed
    passed.remove()


def passes_sent(request: list[BaseMessage]) -> Any:
    opening = request[1].content
    assert isinstance(opening, list)
    block = opening[1]
    assert isinstance(block, dict)
    return json.loads(block["text"].partition("\n\n<passed>\n")[2].removesuffix("\n</passed>"))


def make_stale(who: Someone) -> None:
    run(
        who.database_url,
        "UPDATE interviews SET running_since = now() - :stale WHERE person_id = :person",
        stale=STALE_AFTER + timedelta(seconds=1),
        person=who.person_id(),
    )
