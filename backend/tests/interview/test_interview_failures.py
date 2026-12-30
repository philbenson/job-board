"""Runs that fail: what each says, what it does to the key, and how a retry goes on."""

import asyncio
import secrets

import anthropic
import pytest
from canned_anthropic import EMPTY_BALANCE, OWN_LIMIT, TIER_CAP, TIER_CAP_CODE
from failed_replies import cut_off, declined, never_connected, status_error, timed_out
from interview_service import (
    ANSWER,
    FIRST_QUESTION,
    GAPS,
    KEY,
    NEXT_QUESTION,
    REPLY_SENTINEL,
    SERVICE_KEY,
    Passes,
    Service,
    answer,
    interview_row,
    key_failure,
    make_stale,
    passes_sent,
    read,
    retry,
    said,
    save_key,
    save_resume_text,
    saved,
    saver_rows,
    start,
    steps_kept,
    waiting_on_the_first_question,
)
from interview_service import passed_on as passed_on
from interview_service import ready as ready
from interview_service import service as service
from interview_service import someone as someone
from langchain_core.messages import AIMessage
from planted_questions import KEY_GOES
from profile_requests import Someone
from scripted_model import Hold, calling
from table_rows import run

from job_board.interview import graph, runs
from job_board.interview.routes import NO_WORKING_KEY, NOT_WAITING
from job_board.model_key.sealing import seal
from job_board.providers.failed_requests import UnreadableReply


async def test_a_refused_key_fails_the_run_marks_the_key_and_a_retry_goes_on_from_the_saved_step(
    service: Service, ready: Someone
) -> None:
    await waiting_on_the_first_question(service, ready)
    service.script(status_error(401), AIMessage(NEXT_QUESTION))
    await answer(service, ready, ANSWER)
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"]) == ("failed", "rejected")
    assert failed["missing"] == ["working-key"]
    assert failed["entries"] == [said("interviewer", FIRST_QUESTION), said("person", ANSWER)]
    assert key_failure(ready) == "rejected"
    refused = await answer(service, ready, ANSWER)
    assert (refused.status_code, refused.json()) == (409, {"detail": NOT_WAITING})
    refused = await retry(service, ready)
    assert (refused.status_code, refused.json()) == (409, {"detail": NO_WORKING_KEY})

    # As if the person saved a working key again.
    run(
        ready.database_url,
        "UPDATE model_keys SET failure = NULL, failed_at = NULL WHERE person_id = :person",
        person=ready.person_id(),
    )
    retried = await retry(service, ready)
    assert retried.status_code == 202
    assert retried.json()["status"] == "running"
    await service.settled()

    interview = await read(service, ready)
    assert (interview["status"], interview["failure"]) == ("waiting", None)
    assert interview["entries"] == [
        said("interviewer", FIRST_QUESTION),
        said("person", ANSWER),
        said("interviewer", NEXT_QUESTION),
    ]
    _first, failing, retried_request = service.model.requests
    assert retried_request == failing  # asked again from the step saved before the failure


async def test_a_key_saved_again_while_the_run_waited_on_the_model_is_not_marked(
    service: Service, ready: Someone
) -> None:
    refused = Hold(status_error(401))
    service.script(refused)
    await start(service, ready)
    await refused.reached.wait()
    # The person saves a new key while the model is refusing the one the run opened.
    new_key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    person = ready.person_id()
    run(
        ready.database_url,
        "UPDATE model_keys SET sealed_key = :sealed, last_four = :last_four, checked_at = now() "
        "WHERE person_id = :person",
        person=person,
        sealed=seal(new_key, person, "anthropic", service_key=SERVICE_KEY),
        last_four=new_key[-4:],
    )
    refused.released.set()
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"], failed["missing"]) == ("failed", "rejected", [])
    assert key_failure(ready) is None


@pytest.mark.parametrize("goes", KEY_GOES.values(), ids=KEY_GOES)
async def test_a_turn_whose_key_goes_as_the_model_answers_stops_and_a_retry_goes_on_on_the_next(
    service: Service, ready: Someone, goes: str
) -> None:
    await waiting_on_the_first_question(service, ready)
    held = Hold(calling(("save_gaps", GAPS)))
    service.script(held, AIMessage(NEXT_QUESTION))
    await answer(service, ready, ANSWER)
    await held.reached.wait()
    run(ready.database_url, goes, person=ready.person_id())
    held.released.set()
    await service.settled()

    stopped = await read(service, ready)
    assert (stopped["status"], stopped["failure"]) == ("failed", "key-gone")
    # What the reply said was paid for, so what it saved is kept.
    assert stopped["entries"][-1] == saved("gaps")
    assert len(service.model.requests) == 2

    run(ready.database_url, KEY_GOES["removed"], person=ready.person_id())
    save_key(ready)
    await retry(service, ready)
    await service.settled()
    assert (await read(service, ready))["question"] == NEXT_QUESTION
    assert len(service.model.requests) == 3


async def test_an_answer_whose_run_failed_on_arrival_takes_a_retry_and_no_second_answer(
    service: Service, ready: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    await waiting_on_the_first_question(service, ready)

    async def unreadable(*_: object) -> str:
        raise RuntimeError("the profile would not read")

    monkeypatch.setattr(graph, "profile_json", unreadable)  # fails the ask node, after the answer
    await answer(service, ready, ANSWER)
    await service.settled()
    monkeypatch.undo()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"], failed["question"]) == (
        "failed",
        "unexpected",
        None,
    )
    refused = await answer(service, ready, "Something else entirely.")
    assert (refused.status_code, refused.json()) == (409, {"detail": NOT_WAITING})
    service.script(AIMessage(NEXT_QUESTION))
    assert (await retry(service, ready)).status_code == 202
    await service.settled()
    assert (await read(service, ready))["entries"] == [
        said("interviewer", FIRST_QUESTION),
        said("person", ANSWER),  # the answer saved before the failure, sent once
        said("interviewer", NEXT_QUESTION),
    ]


@pytest.mark.parametrize(
    ("reply", "failure"),
    [
        (status_error(500), "server-error"),
        (UnreadableReply("TypeError"), "server-error"),
        (status_error(418), "refused"),
        (status_error(403), "refused"),  # not in Anthropic's own words
        (timed_out(), "timed-out"),
        (never_connected(), "connection-error"),
        (cut_off(), "cut-off"),
        (declined(), "declined"),
        (AIMessage(""), "empty-reply"),
        (RuntimeError("no such thing"), "unexpected"),
    ],
    ids=[
        "server-error",
        "unreadable-reply",
        "refused",
        "not-anthropics-own-refusal",
        "timed-out",
        "never-connected",
        "cut-off",
        "declined",
        "empty-reply",
        "unexpected",
    ],
)
async def test_a_failed_run_records_why_leaves_the_key_and_can_be_retried(
    service: Service, ready: Someone, reply: AIMessage | BaseException, failure: str
) -> None:
    service.script(reply, AIMessage(FIRST_QUESTION))
    await start(service, ready)
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"], failed["entries"]) == ("failed", failure, [])
    assert key_failure(ready) is None
    assert interview_row(ready).run_id is None
    assert steps_kept(ready) == 1  # a failed run prunes as a finished one does

    assert (await retry(service, ready)).status_code == 202
    await service.settled()
    interview = await read(service, ready)
    assert (interview["status"], interview["question"]) == ("waiting", FIRST_QUESTION)


@pytest.mark.parametrize(
    "reply", [cut_off(), declined(), AIMessage("")], ids=["cut off", "declined", "empty"]
)
@pytest.mark.parametrize("failing", ["the first turn", "an answer's turn", "after a save"])
async def test_a_reply_that_was_paid_for_and_could_not_be_kept_is_counted(
    service: Service, ready: Someone, reply: AIMessage, failing: str
) -> None:
    before: list[AIMessage] = []
    if failing != "the first turn":
        await waiting_on_the_first_question(service, ready)
        before.append(AIMessage(FIRST_QUESTION))
    if failing == "after a save":
        before.append(calling(("save_gaps", GAPS)))
    service.script(*before[1:], reply, reply, AIMessage(NEXT_QUESTION))
    await (answer(service, ready, ANSWER) if before else start(service, ready))
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["model_calls"]) == ("failed", len(before) + 1)
    for _ in range(2):
        assert (await retry(service, ready)).status_code == 202
        await service.settled()
    interview = await read(service, ready)
    assert (interview["status"], interview["question"]) == ("waiting", NEXT_QUESTION)
    # The page shows what the person's key was asked, and the limit counts the same.
    assert interview["model_calls"] == len(service.model.requests) == len(before) + 3


async def test_a_request_no_reply_came_to_is_not_counted(service: Service, ready: Someone) -> None:
    service.script(status_error(500), timed_out(), AIMessage(FIRST_QUESTION))
    await start(service, ready)
    await service.settled()
    for _ in range(2):
        await retry(service, ready)
        await service.settled()

    interview = await read(service, ready)
    assert (interview["status"], interview["model_calls"]) == ("waiting", 1)


async def test_a_count_that_cannot_be_written_leaves_the_failure_as_it_was(
    service: Service,
    ready: Someone,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def gone(*_: object, **__: object) -> None:
        raise ConnectionError(f"the database went away with {REPLY_SENTINEL}")

    monkeypatch.setattr(service.app.state.interview_graph, "aupdate_state", gone)
    service.script(cut_off())
    await start(service, ready)
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"], failed["model_calls"]) == ("failed", "cut-off", 0)
    assert "could not count a reply: ConnectionError" in caplog.text
    assert REPLY_SENTINEL not in caplog.text


async def test_an_answer_given_under_a_key_that_will_not_open_is_kept_and_a_retry_goes_on_with_it(
    service: Service, ready: Someone
) -> None:
    await waiting_on_the_first_question(service, ready)
    person = ready.person_id()
    run(ready.database_url, KEY_GOES["removed"], person=person)
    save_key(ready, sealed=seal(KEY, person, "anthropic", service_key=secrets.token_bytes(32)))
    assert (await answer(service, ready, ANSWER)).status_code == 202
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"]) == ("failed", "not-sealed-here")
    assert failed["entries"][-1] == said("person", ANSWER)
    assert len(service.model.requests) == 1

    run(ready.database_url, KEY_GOES["removed"], person=person)
    save_key(ready)
    service.script(AIMessage(NEXT_QUESTION))
    assert (await retry(service, ready)).status_code == 202
    await service.settled()
    interview = await read(service, ready)
    assert (interview["status"], interview["question"]) == ("waiting", NEXT_QUESTION)
    assert interview["entries"][1:] == [
        said("person", ANSWER),
        said("interviewer", NEXT_QUESTION),
    ]
    assert len(service.model.requests) == 2


async def test_an_answer_whose_run_could_record_nothing_is_not_asked_for_again(
    service: Service, ready: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    await waiting_on_the_first_question(service, ready)

    async def gone(*_: object) -> None:
        raise ConnectionError("the database went away")

    # The answer is saved with the pause it ends, then neither the step nor the claim's
    # release can be.
    monkeypatch.setattr(graph, "profile_json", gone)
    monkeypatch.setattr(runs, "release_claim", gone)
    await answer(service, ready, ANSWER)
    await service.settled()
    monkeypatch.undo()
    make_stale(ready)

    cut_short = await read(service, ready)
    assert (cut_short["status"], cut_short["failure"], cut_short["question"]) == (
        "failed",
        "interrupted",
        None,
    )
    service.script(AIMessage(NEXT_QUESTION))
    assert (await retry(service, ready)).status_code == 202
    await service.settled()
    assert (await read(service, ready))["entries"] == [
        said("interviewer", FIRST_QUESTION),
        said("person", ANSWER),
        said("interviewer", NEXT_QUESTION),
    ]
    assert len(service.model.requests) == 2


async def test_a_run_that_ended_and_could_not_let_go_of_its_claim_is_put_right_at_no_cost(
    service: Service, ready: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def gone(*_: object) -> None:
        raise ConnectionError("the database went away")

    monkeypatch.setattr(runs, "release_claim", gone)
    await waiting_on_the_first_question(service, ready)
    monkeypatch.undo()
    make_stale(ready)
    assert (await read(service, ready))["failure"] == "interrupted"

    await retry(service, ready)
    await service.settled()
    interview = await read(service, ready)
    assert (interview["status"], interview["question"]) == ("waiting", FIRST_QUESTION)
    assert len(service.model.requests) == 1


async def test_a_reply_that_never_ends_is_waited_for_no_longer_than_the_limit(
    service: Service, ready: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As a reply that trickles in does: each of the client's own waits is a short one.
    monkeypatch.setattr(graph, "reply_seconds", lambda _: 0.01, raising=False)
    trickling = Hold(AIMessage(FIRST_QUESTION))
    service.script(trickling)
    await start(service, ready)
    try:
        async with asyncio.timeout(5):
            await service.settled()
    finally:
        trickling.released.set()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"]) == ("failed", "timed-out")


@pytest.mark.parametrize(
    ("refusal", "marked"),
    [
        (status_error(400, EMPTY_BALANCE), "no-credit"),
        (status_error(400, OWN_LIMIT), None),
        (status_error(429, TIER_CAP, TIER_CAP_CODE), None),
    ],
    ids=["empty balance", "own limit", "tier's cap"],
)
async def test_an_empty_balance_and_a_spending_limit_stop_the_run_as_no_credit(
    service: Service, ready: Someone, refusal: anthropic.APIStatusError, marked: str | None
) -> None:
    service.script(refusal)
    await start(service, ready)
    await service.settled()

    failed = await read(service, ready)
    assert (failed["status"], failed["failure"]) == ("failed", "no-credit")
    assert key_failure(ready) == marked  # a spending limit lifts by itself


@pytest.mark.parametrize(
    ("sealed_for", "failure"),
    [("another service key", "not-sealed-here"), ("another person", "unopenable")],
)
async def test_a_key_that_will_not_open_fails_the_start_and_a_retry_starts_it_afresh(
    service: Service, someone: Someone, passed_on: Passes, sealed_for: str, failure: str
) -> None:
    person = someone.person_id()
    if sealed_for == "another service key":
        sealed = seal(KEY, person, "anthropic", service_key=secrets.token_bytes(32))
    else:
        sealed = seal(KEY, person + 1, "anthropic", service_key=SERVICE_KEY)
    save_key(someone, sealed=sealed)
    save_resume_text(someone)
    service.script(AIMessage(FIRST_QUESTION))
    await start(service, someone)
    await service.settled()

    failed = await read(service, someone)
    assert (failed["status"], failed["failure"]) == ("failed", failure)
    assert service.keys == []
    assert saver_rows(someone.database_url, interview_row(someone).thread_id) == 0

    run(
        someone.database_url,
        "UPDATE model_keys SET sealed_key = :sealed WHERE person_id = :person",
        sealed=seal(KEY, person, "anthropic", service_key=SERVICE_KEY),
        person=person,
    )
    passed_on.add(someone, "Harbour Engineer", "Too far.")
    assert (await retry(service, someone)).status_code == 202
    await service.settled()
    assert [passed["reason"] for passed in passes_sent(service.model.requests[0])] == ["Too far."]
    interview = await read(service, someone)
    assert (interview["status"], interview["question"]) == ("waiting", FIRST_QUESTION)
    assert interview["entries"] == [said("interviewer", FIRST_QUESTION)]
