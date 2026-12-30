"""A person's key of each provider, saved and used through the code the service runs.

Nothing stands in for a model here but the provider's own address, which is a
local server's, so what is held is that a key's row alone decides who is asked.
The address of each provider the key is not of is a port that answers nobody.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

import pytest
from canned_anthropic import OWN_LIMIT
from canned_anthropic import error as anthropic_error
from canned_google import error as google_error
from canned_openai import SEALED
from canned_openai import error as openai_error
from canned_openai import failed as openai_failed
from canned_providers import ANTHROPICS, EVERY, GOOGLES, OPENAIS, Canned
from canned_server import CannedServer, Reply, canned_server
from planted_briefs import DRAFT, save_resume
from planted_leads import Planted, Reader
from sqlalchemy.ext.asyncio import AsyncEngine
from table_rows import run
from test_interview_routes import (
    RESUME,
    answer,
    interview_service,
    key_failure,
    read,
    retry,
    save_key,
    save_resume_text,
    signed_up,
    start,
)
from test_scoring_batch import SERVICE_KEY, add_person, add_posting
from test_scoring_batch import engine as engine  # emptied of everybody and every posting
from usage_rows import counted_for

from job_board.briefs.asking import take_brief
from job_board.briefs.runs import write_brief
from job_board.database import make_sessionmaker
from job_board.interview.routes import interview_model_factory
from job_board.model_runs.one_run import RunServices
from job_board.questions.asking import take_question
from job_board.questions.runs import answer_question
from job_board.scoring.batch import BatchResult, score_person
from job_board.tailoring.asking import take_resume
from job_board.tailoring.runs import write_resume

KEY = "a-key-a-person-made-with-the-provider"
RATED = '{"score": 4, "reason": "A close match."}'
GAPS = {"apply_with": ["Kubernetes"], "trade_offs": []}
# The one line of the resume that is checked here, given back word for word.
TAILORED = {
    "contact": [],
    "sections": [{"heading": "Experience", "lines": [{"text": RESUME, "rests_on": [1]}]}],
}


@contextmanager
def answering(
    canned: Canned, *replies: Reply, monkeypatch: pytest.MonkeyPatch, closed_port: int
) -> Iterator[CannedServer]:
    """The provider's own address answers ``replies`` in turn, and no other's answers anything."""
    with canned_server(*replies) as server:
        for each in EVERY:
            address = server.url if each is canned else f"http://127.0.0.1:{closed_port}"
            monkeypatch.setattr(*each.address, address)
        yield server


def holding(server: CannedServer, key: str) -> list[int]:
    """How many of each request's headers hold the key."""
    return [sum(key in value for value in request.headers.values()) for request in server.received]


async def scored(engine: AsyncEngine, person: int) -> BatchResult:
    sessions = make_sessionmaker(engine)
    return await score_person(engine, sessions, person, service_key=SERVICE_KEY, model_factory=None)


@pytest.mark.parametrize("canned", EVERY, ids=lambda canned: canned.provider.code)
async def test_a_key_is_checked_saved_and_used_with_its_own_provider_alone(
    canned: Canned,
    engine: AsyncEngine,
    module_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    closed_port: int,
) -> None:
    code, model = canned.provider.code, canned.provider.model
    replies = [
        canned.said("The model's own entry, which says nothing that is read."),
        canned.said("What would you apply without?"),
        canned.said(RATED),
        canned.said("None of them is."),
        canned.said(json.dumps(DRAFT)),
        canned.said(json.dumps(TAILORED)),
    ]
    sessions = make_sessionmaker(engine)
    posting = await add_posting(engine)
    with answering(canned, *replies, monkeypatch=monkeypatch, closed_port=closed_port) as server:
        for who in signed_up(module_database_url):
            save_resume_text(who)
            person = who.person_id()
            run(
                module_database_url,
                "INSERT INTO profiles (person_id, document) "
                'VALUES (:person, \'{"target_titles": ["Staff Engineer"]}\')',
                person=person,
            )
            async with interview_service(module_database_url) as service:
                del service.app.dependency_overrides[interview_model_factory]
                saved = await service.client.put(
                    "/model-key", headers=who.headers, json={"provider": code, "key": KEY}
                )
                assert (saved.status_code, saved.json()["provider"]) == (200, code)
                assert (await start(service, who)).status_code == 202
                await service.settled()
                assert (await read(service, who))["question"] == "What would you apply without?"

            assert (await scored(engine, person)).rated == 1
            async with sessions() as session:
                asked = await take_question(session, person, "Is any of them remote?", None)
                wanted = await take_brief(session, person, posting)
                resume = await take_resume(session, person, posting)
            await answer_question(RunServices(sessions, SERVICE_KEY, None), asked)
            await write_brief(RunServices(sessions, SERVICE_KEY, None), wanted)
            await write_resume(RunServices(sessions, SERVICE_KEY, None), resume)

            assert holding(server, KEY) == [1, 1, 1, 1, 1, 1]
            assert {
                (row.model, row.reason)
                for row in run(
                    module_database_url,
                    "SELECT model, reason FROM scores WHERE person_id = :person",
                    person=person,
                )
            } == {(model, "A close match.")}
            assert set(counted_for(module_database_url, person)) == {
                ("interview", model),
                ("scoring", model),
                ("questions", model),
                ("briefs", model),
                ("resumes", model),
            }
            brief, tailored = run(
                module_database_url,
                "SELECT failure, document FROM lead_writings ORDER BY kind",
            )
            assert (brief.failure, brief.document["job"]) == (None, DRAFT["job"])
            assert (tailored.failure, tailored.document["replaced"]) == (None, 0)


@pytest.mark.parametrize(
    ("canned", "refusal", "reason"),
    [
        (ANTHROPICS, anthropic_error(400, "invalid_request_error", OWN_LIMIT), "spend-limit"),
        (OPENAIS, openai_error(429, "project_spend_limit_exceeded"), "spend-limit"),
        (GOOGLES, google_error(429, "RESOURCE_EXHAUSTED"), "rate-limited"),
    ],
    ids=["anthropic", "openai", "google"],
)
async def test_the_key_says_why_scoring_last_stopped_until_one_is_saved_again(
    canned: Canned,
    refusal: Reply,
    reason: str,
    engine: AsyncEngine,
    module_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    closed_port: int,
) -> None:
    accepted = canned.said("The model's own entry, which says nothing that is read.")
    await add_posting(engine)
    with answering(
        canned, accepted, refusal, accepted, monkeypatch=monkeypatch, closed_port=closed_port
    ):
        for who in signed_up(module_database_url):
            run(
                module_database_url,
                "INSERT INTO profiles (person_id, document) "
                'VALUES (:person, \'{"target_titles": ["Staff Engineer"]}\')',
                person=who.person_id(),
            )
            async with interview_service(module_database_url) as service:
                key = {"provider": canned.provider.code, "key": KEY}
                await service.client.put("/model-key", headers=who.headers, json=key)
                batch = await scored(engine, who.person_id())
                assert (batch.end, batch.reason) == ("stopped", reason)

                read = await service.client.get("/model-key", headers=who.headers)
                assert (read.json()["failure"], read.json()["scoring_stopped"]) == (None, reason)
                assert datetime.fromisoformat(read.json()["scoring_stopped_at"]).tzinfo is not None

                again = await service.client.put("/model-key", headers=who.headers, json=key)
                assert again.json()["scoring_stopped"] is None
                assert again.json()["scoring_stopped_at"] is None


COUNTRY = "unsupported_country_region_territory"


@pytest.mark.parametrize(
    ("canned", "refusal", "failure"),
    [
        (OPENAIS, openai_error(403, COUNTRY), "country-refused"),
        (GOOGLES, google_error(400, "FAILED_PRECONDITION"), "billing-or-country"),
        (
            GOOGLES,
            google_error(400, "FAILED_PRECONDITION", said="User location is not supported."),
            "country-refused",
        ),
    ],
    ids=["openai", "google, for either", "google"],
)
async def test_a_refusal_that_can_be_of_where_the_service_asks_from_ends_each_use_and_marks_no_key(
    canned: Canned,
    refusal: Reply,
    failure: str,
    engine: AsyncEngine,
    module_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    closed_port: int,
) -> None:
    code = canned.provider.code
    person = await add_person(engine, key=KEY, provider=code)
    posting = await add_posting(engine)
    await add_posting(engine, title="Platform Lead")
    sessions = make_sessionmaker(engine)
    with answering(canned, refusal, monkeypatch=monkeypatch, closed_port=closed_port) as server:
        batch = await scored(engine, person)
        assert (batch.end, batch.reason, batch.rated) == ("stopped", failure, 0)
        assert len(server.received) == 1  # the next posting would be refused as this one was
        # Only the one a person may put right by setting up billing is kept for them.
        kept = failure if failure == "billing-or-country" else None
        (key,) = run(module_database_url, "SELECT scoring_stopped FROM model_keys")
        assert key.scoring_stopped == kept
        assert run(module_database_url, "SELECT id FROM unrated_requests") == []  # it cost nothing

        async with sessions() as session:
            asked = await take_question(session, person, "Is any of them remote?", None)
        await answer_question(RunServices(sessions, SERVICE_KEY, None), asked)
        (question,) = run(module_database_url, "SELECT failure FROM lead_questions")
        assert question.failure == failure

        planted, reader = Planted(module_database_url), Reader(person, {})
        planted.score(reader, posting)
        save_resume(planted, reader)
        planted.remove()  # closes its connections; it made neither the person nor the posting
        async with sessions() as session:
            wanted = await take_brief(session, person, posting)
            resume = await take_resume(session, person, posting)
        await write_brief(RunServices(sessions, SERVICE_KEY, None), wanted)
        await write_resume(RunServices(sessions, SERVICE_KEY, None), resume)
        written = run(module_database_url, "SELECT failure FROM lead_writings")
        assert [one.failure for one in written] == [failure, failure]

        for who in signed_up(module_database_url):
            save_key(who, provider=code)
            save_resume_text(who)
            async with interview_service(module_database_url) as service:
                del service.app.dependency_overrides[interview_model_factory]
                assert (await start(service, who)).status_code == 202
                await service.settled()
                interview = await read(service, who)
            assert (interview["status"], interview["failure"]) == ("failed", failure)

            keys = run(module_database_url, "SELECT failure FROM model_keys")
            assert [key.failure for key in keys] == [None, None]


@pytest.mark.parametrize(
    ("answer", "counted"),
    [
        (openai_error(429, "rate_limit_exceeded"), []),
        (openai_failed("rate_limit_exceeded", "Slow down."), [("rate-limited", False)]),
    ],
    ids=["refused", "a reply that began"],
)
async def test_a_reply_that_began_and_failed_counts_and_a_refusal_of_the_same_name_does_not(
    answer: Reply,
    counted: list[tuple[str, bool]],
    engine: AsyncEngine,
    module_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    closed_port: int,
) -> None:
    person = await add_person(engine, key=KEY, provider="openai")
    await add_posting(engine)
    with answering(OPENAIS, answer, monkeypatch=monkeypatch, closed_port=closed_port):
        batch = await scored(engine, person)
    assert (batch.end, batch.reason) == ("stopped", "rate-limited")
    kept = run(module_database_url, "SELECT reason, posting_waits FROM unrated_requests")
    assert [(one.reason, one.posting_waits) for one in kept] == counted


@pytest.mark.parametrize(
    ("refused", "reason"),
    [
        (
            openai_error(403, "misalignment_policy_violation"),
            "refused-403 (misalignment_policy_violation)",
        ),
        (openai_failed("invalid_prompt", "It was flagged."), "refused-200 (invalid_prompt)"),
    ],
    ids=["by its status", "in a reply that came as a success"],
)
async def test_a_posting_openai_refuses_to_read_is_passed_over_and_the_next_is_rated(
    refused: Reply,
    reason: str,
    engine: AsyncEngine,
    module_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    closed_port: int,
) -> None:
    person = await add_person(engine, key=KEY, provider="openai")
    await add_posting(engine)
    await add_posting(engine, title="Platform Lead")
    with answering(
        OPENAIS, refused, OPENAIS.said(RATED), monkeypatch=monkeypatch, closed_port=closed_port
    ) as server:
        batch = await scored(engine, person)

    assert (batch.rated, len(server.received)) == (1, 2)
    (key,) = run(module_database_url, "SELECT failure FROM model_keys")
    assert key.failure is None
    (waits,) = run(module_database_url, "SELECT reason, posting_waits FROM unrated_requests")
    assert (waits.reason, waits.posting_waits) == (reason, True)


async def test_an_interview_goes_on_with_a_key_of_another_account_saved_after_a_tool_ran(
    module_database_url: str, monkeypatch: pytest.MonkeyPatch, closed_port: int
) -> None:
    """What the first key's model thought opens for the first account alone: it stays behind."""
    second = "a-key-of-another-account-of-the-same-provider"
    entry = OPENAIS.said("The model's own entry.")
    replies = [
        entry,
        OPENAIS.said("What would you apply without?"),
        OPENAIS.calling("save_gaps", GAPS),
        openai_error(401, "invalid_api_key"),
        entry,
        OPENAIS.said("Where will you work?"),
        OPENAIS.said("What pay would you take?"),
    ]
    with answering(OPENAIS, *replies, monkeypatch=monkeypatch, closed_port=closed_port) as server:
        for who in signed_up(module_database_url):
            save_resume_text(who)
            async with interview_service(module_database_url) as service:
                del service.app.dependency_overrides[interview_model_factory]
                for key in (KEY, second):
                    saved = await service.client.put(
                        "/model-key", headers=who.headers, json={"provider": "openai", "key": key}
                    )
                    assert saved.status_code == 200
                    if key == second:
                        assert (await retry(service, who)).status_code == 202
                        await service.settled()
                        continue
                    assert (await start(service, who)).status_code == 202
                    await service.settled()
                    assert (await answer(service, who, "Without Kubernetes.")).status_code == 202
                    await service.settled()
                    assert (await read(service, who))["failure"] == "rejected"
                    assert key_failure(who) == "rejected"
                assert (await answer(service, who, "Near Porto.")).status_code == 202
                await service.settled()
                assert (await read(service, who))["question"] == "What pay would you take?"

    assert holding(server, KEY) == [1, 1, 1, 1, 0, 0, 0]
    assert holding(server, second) == [0, 0, 0, 0, 1, 1, 1]
    sent = [
        [item.get("type", "message") for item in request.body.get("input", [])]
        for request in server.received
    ]
    # Its own thinking goes back to each key, and the call with its result to both.
    assert sent[3].count("reasoning") == 2
    assert sent[5].count("reasoning") == 0
    assert sent[5][-2:] == ["function_call", "function_call_output"]
    assert SEALED not in str(server.received[5].body)
    assert sent[6].count("reasoning") == 1
