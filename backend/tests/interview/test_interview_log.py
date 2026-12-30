"""The log of an interview: nobody's words are in it, and a provider's failure is by its code."""

import logging

import pytest
from failed_replies import status_error
from interview_service import REPLY_SENTINEL, RESUME_SENTINEL, Service, answer, read, start
from interview_service import ready as ready
from interview_service import service as service
from interview_service import someone as someone
from langchain_core.messages import AIMessage
from profile_requests import Someone
from scripted_model import calling

from job_board.logging_setup import LOGGER_NAME

# Sentinels: none of them may reach a log line.
ANSWER_SENTINEL = "answer-sentinel-9b2e"
PROFILE_SENTINEL = "profile-sentinel-7c41"  # in the profile as stored before the start
SAVED_SENTINEL = "saved-sentinel-e86b"  # in the profile as the interviewer's tool saves it


async def test_no_log_line_quotes_the_resume_an_answer_the_profile_or_a_reply(
    service: Service, ready: Someone, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    # The service sets its own loggers to info, which would drop their debug lines unread.
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    stored_rule = f"No advertising. {PROFILE_SENTINEL}"
    saved_rules = {"rules": [stored_rule, f"No agencies. {SAVED_SENTINEL}"]}
    headers = ready.headers
    stored = await service.client.put(
        "/profile/own-rules", json={"rules": [stored_rule]}, headers=headers
    )
    assert stored.status_code == 200
    service.script(AIMessage(f"Which titles? {REPLY_SENTINEL}"))
    await start(service, ready)
    await service.settled()
    service.script(
        calling(("save_own_rules", saved_rules)),
        RuntimeError(f"stopped on {REPLY_SENTINEL} after {ANSWER_SENTINEL}"),
    )
    await answer(service, ready, f"Staff engineer. {ANSWER_SENTINEL}")
    await service.settled()

    assert (await read(service, ready))["failure"] == "unexpected"
    profile = await service.client.get("/profile", headers=headers)
    assert profile.json()["own_rules"] == saved_rules  # the tool's save ran before the failure
    logged = caplog.text
    assert "RuntimeError" in logged  # the failure is logged, by its type's name
    sentinels = (RESUME_SENTINEL, ANSWER_SENTINEL, PROFILE_SENTINEL, SAVED_SENTINEL, REPLY_SENTINEL)
    assert [sentinel for sentinel in sentinels if sentinel in logged] == []


async def test_a_failure_anthropic_gave_is_logged_by_its_code_and_never_its_message(
    service: Service, ready: Someone, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    # The service sets its own loggers to info, which would drop their debug lines unread.
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    said = f"overloaded while reading {RESUME_SENTINEL} and {REPLY_SENTINEL}"
    service.script(status_error(500, said))
    await start(service, ready)
    await service.settled()

    assert (await read(service, ready))["failure"] == "server-error"
    logged = caplog.text
    assert "the interview's run failed: server-error" in logged
    for sentinel in (RESUME_SENTINEL, REPLY_SENTINEL):
        assert sentinel not in logged
