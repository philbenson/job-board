"""A run of the interviewer: the steps it keeps, its claim on the interview, and a shutdown."""

import asyncio
import inspect
import itertools
import re
import secrets
import uuid
from datetime import timedelta
from typing import Any

import pytest
from failed_replies import declined, status_error, timed_out
from interview_service import (
    ANSWER,
    FIRST_QUESTION,
    GAPS,
    KEY,
    NEXT_QUESTION,
    RESUME_SENTINEL,
    SAVER_TABLES,
    Service,
    answer,
    interview_row,
    interview_service,
    make_stale,
    read,
    retry,
    said,
    save_key,
    save_resume_text,
    start,
    steps_kept,
    waiting_on_the_first_question,
)
from interview_service import ready as ready
from interview_service import service as service
from interview_service import someone as someone
from langchain_core.messages import AIMessage
from profile_requests import Someone
from psycopg.errors import DeadlockDetected
from psycopg_pool import AsyncConnectionPool
from repository_paths import REPOSITORY
from scripted_model import Hold, calling
from table_rows import run

from job_board.interview import graph, runs
from job_board.interview.claims import STALE_AFTER, release_claim, renew_claim
from job_board.interview.model import reply_seconds
from job_board.logging_setup import LOGGER_NAME
from job_board.model_key.sealing import seal
from job_board.model_runs.tasks import SHUTDOWN_GRACE_SECONDS
from job_board.providers.named import PROVIDERS
from job_board.usage.counting import WRITE_SECONDS


async def test_each_run_keeps_only_its_last_step_and_the_next_run_goes_on_from_it(
    service: Service, ready: Someone
) -> None:
    await waiting_on_the_first_question(service, ready)
    assert steps_kept(ready) == 1

    service.script(status_error(500))
    await answer(service, ready, ANSWER)
    await service.settled()
    assert steps_kept(ready) == 1

    service.script(AIMessage(NEXT_QUESTION))
    assert (await retry(service, ready)).status_code == 202  # goes on from the last step
    await service.settled()
    assert steps_kept(ready) == 1

    service.script(AIMessage("Noted. Anything else?"))
    assert (await answer(service, ready, "Remote, from Lisbon.")).status_code == 202
    await service.settled()
    assert steps_kept(ready) == 1
    interview = await read(service, ready)
    assert interview["entries"] == [
        said("interviewer", FIRST_QUESTION),
        said("person", ANSWER),
        said("interviewer", NEXT_QUESTION),
        said("person", "Remote, from Lisbon."),  # resumed the pause
        said("interviewer", "Noted. Anything else?"),
    ]
    assert len(service.model.requests) == 4


async def test_a_run_whose_steps_will_not_prune_ends_as_it_would_have_and_says_so(
    service: Service,
    ready: Someone,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def will_not_prune(thread_ids: Any, *, strategy: str) -> None:
        raise RuntimeError(f"no pruning {RESUME_SENTINEL}")

    monkeypatch.setattr(service.app.state.interview_saver, "aprune", will_not_prune)
    await waiting_on_the_first_question(service, ready)

    interview = await read(service, ready)
    assert (interview["status"], interview["question"]) == ("waiting", FIRST_QUESTION)
    assert interview_row(ready).run_id is None
    [warning] = [record for record in caplog.records if "prune" in record.getMessage()]
    assert warning.getMessage() == (
        f"person {ready.person_id()}: could not prune the interview's steps: RuntimeError"
    )


async def test_a_run_whose_claim_was_taken_over_as_it_ended_prunes_nothing(
    service: Service, ready: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = runs._run  # noqa: SLF001 (where a claimed run begins and ends)
    taking_over = str(uuid.uuid4())

    async def taken_over_as_it_ends(*arguments: Any) -> Any:
        outcome = await ran(*arguments)
        run(
            ready.database_url,
            "UPDATE interviews SET run_id = :run, running_since = now() WHERE person_id = :p",
            run=taking_over,
            p=ready.person_id(),
        )
        return outcome

    monkeypatch.setattr(runs, "_run", taken_over_as_it_ends)
    service.script(AIMessage(FIRST_QUESTION))
    await start(service, ready)
    await service.settled()

    assert steps_kept(ready) > 1  # left for the run that took the claim to prune
    assert interview_row(ready).run_id == taking_over


async def test_a_retry_clears_the_last_failure_so_a_retry_that_goes_quiet_shows_interrupted(
    service: Service, ready: Someone
) -> None:
    quiet = Hold(AIMessage(FIRST_QUESTION))
    service.script(status_error(500), quiet)
    await start(service, ready)
    await service.settled()
    await retry(service, ready)
    await quiet.reached.wait()
    make_stale(ready)

    gone_quiet = await read(service, ready)
    quiet.released.set()
    await service.settled()
    assert (gone_quiet["status"], gone_quiet["failure"]) == ("failed", "interrupted")


async def test_a_stale_claim_is_taken_over_and_the_run_that_held_it_stops_keeping_nothing(
    service: Service,
    ready: Someone,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quiet = Hold(AIMessage("A question from the run that went quiet."))
    taking_over = Hold(AIMessage(FIRST_QUESTION))
    service.script(quiet, taking_over)
    await start(service, ready)
    await quiet.reached.wait()
    make_stale(ready)
    gone_quiet = await read(service, ready)
    assert (gone_quiet["status"], gone_quiet["failure"]) == ("failed", "interrupted")

    assert (await retry(service, ready)).status_code == 202
    await taking_over.reached.wait()
    taken = interview_row(ready).run_id
    quiet_ended = asyncio.Event()

    async def released(*arguments: Any) -> None:
        await release_claim(*arguments)
        quiet_ended.set()

    monkeypatch.setattr(runs, "release_claim", released)
    quiet.released.set()  # the quiet run first, so its release meets the claim that took over
    await quiet_ended.wait()
    row = interview_row(ready)
    assert (row.run_id, row.failure) == (taken, None)
    taking_over.released.set()
    await service.settled()

    interview = await read(service, ready)
    assert (interview["status"], interview["failure"]) == ("waiting", None)
    assert interview["entries"] == [said("interviewer", FIRST_QUESTION)]
    assert "lost its claim" in caplog.text


# The run renews its claim five times in the turn below: around each of its two
# model calls, and before the tool's save. Nought is before the run does anything.
# The first call can fail as well, after the first renewal, or answer after the
# second with a reply that fails the run.
SAVES_AND_ASKS = calling(("save_gaps", GAPS), text="Saved.")


@pytest.mark.parametrize(
    ("renewals", "first_reply"),
    [
        *(pytest.param(renewals, SAVES_AND_ASKS, id=str(renewals)) for renewals in range(6)),
        pytest.param(1, timed_out(), id="as the model times out"),
        pytest.param(2, declined(), id="as the model declines"),
    ],
)
async def test_a_run_whose_person_is_deleted_stops_leaves_nothing_and_is_called_no_fault(
    service: Service,
    ready: Someone,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    renewals: int,
    first_reply: AIMessage | BaseException,
) -> None:
    person = ready.person_id()
    counted = itertools.count(1)

    async def delete_the_person() -> None:
        # On a thread: it waits for the step the saver may be writing meanwhile on this loop.
        await asyncio.to_thread(
            run, ready.database_url, "DELETE FROM people WHERE id = :person", person=person
        )

    async def renewed_and_then_gone(*arguments: Any) -> bool:
        held = await renew_claim(*arguments)
        if next(counted) == renewals:
            assert held
            await delete_the_person()
        return held

    async def gone_first(*arguments: Any) -> Any:
        await delete_the_person()
        return await ran(*arguments)

    await waiting_on_the_first_question(service, ready)
    ran = runs._run  # noqa: SLF001 (where a claimed run begins and ends)
    monkeypatch.setattr(graph, "renew_claim", renewed_and_then_gone)
    if renewals == 0:
        monkeypatch.setattr(runs, "_run", gone_first)
    service.script(first_reply, AIMessage(NEXT_QUESTION))
    await answer(service, ready, ANSWER)
    await service.settled()

    left = {
        table: run(ready.database_url, f"SELECT count(*) FROM {table}")[0][0]
        for table in ("interviews", "profiles", *SAVER_TABLES)
    }
    assert set(left.values()) == {0}, left
    assert_only_its_claim_was_lost(caplog, person)


def assert_only_its_claim_was_lost(caplog: pytest.LogCaptureFixture, person_id: int) -> None:
    # psycopg now and then adds a warning of its own, closing a pipeline the refusal has ended.
    ours = [record for record in caplog.records if record.name.startswith(LOGGER_NAME)]
    assert [record.getMessage() for record in ours if record.levelname != "INFO"] == [
        f"person {person_id}: the interview's run lost its claim and stopped: "
        "another run took it over, or the interview was deleted"
    ]


async def test_a_person_deleted_before_a_key_that_will_not_open_is_tried_is_no_failed_run(
    service: Service,
    someone: Someone,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person = someone.person_id()
    save_key(someone, sealed=seal(KEY, person, "anthropic", service_key=secrets.token_bytes(32)))
    save_resume_text(someone)
    ran = runs._run  # noqa: SLF001 (where a claimed run begins and ends)

    async def gone_first(*arguments: Any) -> Any:
        run(someone.database_url, "DELETE FROM people WHERE id = :person", person=person)
        return await ran(*arguments)

    monkeypatch.setattr(runs, "_run", gone_first)
    await start(service, someone)
    await service.settled()

    assert_only_its_claim_was_lost(caplog, person)


async def test_a_prune_the_persons_deletion_ends_is_called_no_fault(
    service: Service,
    ready: Someone,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person = ready.person_id()

    async def ended_by_the_deletion(thread_ids: Any, *, strategy: str) -> None:
        # Of the two that meet in the saver's tables, PostgreSQL ends the prune.
        run(ready.database_url, "DELETE FROM people WHERE id = :person", person=person)
        raise DeadlockDetected

    monkeypatch.setattr(service.app.state.interview_saver, "aprune", ended_by_the_deletion)
    await waiting_on_the_first_question(service, ready)

    assert_only_its_claim_was_lost(caplog, person)


async def test_shutdown_with_a_run_in_flight_releases_its_claim_and_records_it_interrupted(
    migrated_database_url: str, ready: Someone
) -> None:
    async with interview_service(migrated_database_url, grace_seconds=0.01) as service:
        held = Hold(AIMessage(FIRST_QUESTION))
        service.script(held)
        await start(service, ready)
        await held.reached.wait()

    row = interview_row(ready)
    assert (row.run_id, row.running_since, row.failure) == (None, None, "interrupted")
    assert steps_kept(ready) > 1  # a run cut off by shutdown spends no time pruning
    async with interview_service(migrated_database_url) as service:
        interrupted = await read(service, ready)
        assert (interrupted["status"], interrupted["failure"]) == ("failed", "interrupted")
        service.script(AIMessage(FIRST_QUESTION))
        assert (await retry(service, ready)).status_code == 202
        await service.settled()
        assert (await read(service, ready))["question"] == FIRST_QUESTION


async def test_shutdown_during_a_prune_still_releases_the_claim_and_keeps_the_outcome(
    migrated_database_url: str, ready: Someone, monkeypatch: pytest.MonkeyPatch
) -> None:
    pruning = asyncio.Event()

    async def never_prunes(thread_ids: Any, *, strategy: str) -> None:
        pruning.set()
        await asyncio.Event().wait()

    async with interview_service(migrated_database_url, grace_seconds=0.01) as service:
        monkeypatch.setattr(service.app.state.interview_saver, "aprune", never_prunes)
        service.script(AIMessage(FIRST_QUESTION))
        await start(service, ready)
        await pruning.wait()

    row = interview_row(ready)
    assert (row.run_id, row.running_since, row.failure) == (None, None, None)
    async with interview_service(migrated_database_url) as service:
        interview = await read(service, ready)
        assert (interview["status"], interview["question"]) == ("waiting", FIRST_QUESTION)


def test_a_claim_goes_stale_only_after_the_longest_model_call_and_a_tool_step() -> None:
    # A run renews its claim around each model call; a tool step's few short
    # statements are given a minute more.
    longest = max(reply_seconds(provider) for provider in PROVIDERS.values())
    assert timedelta(seconds=longest) + timedelta(minutes=1) < STALE_AFTER


def number_in(name: str, setting: str) -> int:
    """The number a file at the root of the repository gives a setting."""
    [number] = re.findall(rf"{setting} (\d+)", (REPOSITORY / name).read_text())
    return int(number)


def test_the_host_leaves_a_stopping_service_time_for_each_of_its_waits() -> None:
    # One after another: the requests in flight, the runs, the saver's
    # connections. A service killed sooner leaves a run's claim to go stale.
    requests = number_in("Dockerfile", "--timeout-graceful-shutdown")
    connections = inspect.signature(AsyncConnectionPool.close).parameters["timeout"].default
    waits = requests + SHUTDOWN_GRACE_SECONDS + connections
    # And the count of a reply that came as its run was cut off, when it is held up in full.
    longest = waits + WRITE_SECONDS
    assert (waits, longest) == (55, 58)  # as render.yaml says, and the comment on the grace
    listed = re.findall(r"^ +# +(\d+) s  ", (REPOSITORY / "render.yaml").read_text(), re.MULTILINE)
    assert sum(map(int, listed)) == longest
    assert longest < number_in("render.yaml", "maxShutdownDelaySeconds:")
