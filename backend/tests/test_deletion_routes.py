"""``DELETE /me``: the order its steps keep, and what is answered when one of them fails.

An upload by the same person is put between each pair of steps, because the
resume's file and its row are written apart. What the deletion must reach, table
by table, is ``test_deletion_reach.py``.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from typing import Any

import httpx
import pytest
from local_s3 import LocalBucket
from resume_service import (
    A_PDF,
    Service,
    Someone,
    pdf_headers,
    run,
    service_for,
    storage_settings,
)
from sqlalchemy import text
from waiting_sessions import another_connection, until_waiting

from job_board.deletion import TRIES
from job_board.resumes.store import StoreDidNotAnswer

STORE_DID_NOT_ANSWER = {
    "detail": "Your data is not deleted yet: resume storage did not answer. "
    "Try again, and that finishes it"
}
STORE_NOT_SET_UP = {
    "detail": "Your data is not deleted: resume storage is not set up, "
    "so your resume's file cannot be reached"
}
KEPT_CHANGING = {
    "detail": "Your data is not deleted yet: it kept changing meanwhile. "
    "Try again, and that finishes it"
}
DELETED_MEANWHILE = {
    "detail": "Your data was deleted while the file was on its way, so nothing was kept"
}
STILL_STORED = {
    "detail": "Your data was deleted while the file was on its way, "
    "and resume storage did not answer when asked to remove the file"
}


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


@pytest.fixture
async def service(
    migrated_database_url: str, local_s3: str, s3_bucket: LocalBucket
) -> AsyncIterator[Service]:
    settings = storage_settings(local_s3, s3_bucket.name)
    async with service_for(migrated_database_url, **settings) as running:
        yield running


@pytest.fixture
def left_boards(migrated_database_url: str) -> Iterator[Callable[[], dict[tuple[str, str], Any]]]:
    """The boards kept without their people, by source and board; emptied after the test."""

    def read() -> dict[tuple[str, str], Any]:
        rows = run(migrated_database_url, "SELECT source, board, left_at FROM left_boards")
        return {(row.source, row.board): row.left_at for row in rows}

    yield read
    run(migrated_database_url, "DELETE FROM left_boards")


async def nothing() -> None:
    """A step at which the test does nothing."""


@dataclass
class StoreWithSteps:
    """The service's store, with a step of the test's before and after each file it deletes."""

    store: Any
    before: Callable[[], Awaitable[None]] = nothing
    after: Callable[[], Awaitable[None]] = nothing
    service: Service | None = None
    held: list[tuple[bool, int]] = field(default_factory=list)

    async def put(self, key: str, body: bytes | bytearray) -> None:
        await self.store.put(key, body)

    async def delete(self, key: str) -> None:
        if self.service is not None:
            engine = self.service.app.state.engine
            session = self.service.sessions[-1]
            self.held.append((session.in_transaction(), engine.pool.checkedout()))
        await self.before()
        await self.store.delete(key)
        await self.after()


def once(step: Callable[[], Awaitable[object]]) -> Callable[[], Awaitable[None]]:
    """The step, the first time it is come to and never again."""
    done = False

    async def run_once() -> None:
        nonlocal done
        if not done:
            done = True
            await step()

    return run_once


async def upload(service: Service, person: Someone) -> httpx.Response:
    return await service.client.put("/resume", headers=pdf_headers(person), content=A_PDF)


async def delete_my_data(service: Service, person: Someone) -> httpx.Response:
    return await service.client.delete("/me", headers=person.headers)


def is_there(person: Someone) -> bool:
    found = run(
        person.database_url,
        "SELECT id FROM people WHERE clerk_user_id = :user",
        user=person.clerk_user_id,
    )
    return bool(found)


async def test_removes_the_person_and_their_file_and_a_second_press_is_no_error(
    service: Service, someone: Someone, s3_bucket: LocalBucket
) -> None:
    assert (await upload(service, someone)).status_code == 200

    first = await delete_my_data(service, someone)
    assert (first.status_code, first.content) == (204, b"")
    assert not is_there(someone)
    assert s3_bucket.stored_keys() == []

    second = await delete_my_data(service, someone)
    assert second.status_code == 204
    assert not is_there(someone)


async def test_needs_sign_in(service: Service) -> None:
    assert (await service.client.delete("/me")).status_code == 401


async def test_holds_no_transaction_or_connection_while_the_store_answers(
    service: Service, someone: Someone
) -> None:
    await upload(service, someone)
    watched = StoreWithSteps(service.app.state.resume_store, service=service)
    service.app.state.resume_store = watched

    assert (await delete_my_data(service, someone)).status_code == 204

    assert watched.held == [(False, 0)]


@pytest.mark.parametrize("had_a_resume", [False, True])
@pytest.mark.parametrize("step", ["before", "after"])
async def test_a_resume_that_lands_beside_the_files_deletion_starts_it_over(
    service: Service, someone: Someone, s3_bucket: LocalBucket, step: str, had_a_resume: bool
) -> None:
    if had_a_resume:
        await upload(service, someone)
    store = StoreWithSteps(service.app.state.resume_store)
    answers = []

    async def upload_now() -> None:
        answers.append(await upload(service, someone))

    setattr(store, step, once(upload_now))
    service.app.state.resume_store = store

    deleted = await delete_my_data(service, someone)

    assert (answers[0].status_code, deleted.status_code) == (200, 204)
    assert not is_there(someone)
    assert s3_bucket.stored_keys() == []


async def test_a_resume_being_written_when_the_person_is_locked_is_waited_for(
    service: Service, someone: Someone, s3_bucket: LocalBucket
) -> None:
    """The upload replaces a row, so it holds no lock on the person, only on that row."""
    await upload(service, someone)
    key = someone.key()
    with another_connection(someone.database_url) as uploading:

        async def store_a_file_and_leave_its_row_uncommitted() -> None:
            s3_bucket.put(key, A_PDF)
            uploading.execute(
                text("UPDATE resumes SET uploaded_at = clock_timestamp() WHERE object_key = :key"),
                {"key": key},
            )

        service.app.state.resume_store = StoreWithSteps(
            service.app.state.resume_store,
            after=once(store_a_file_and_leave_its_row_uncommitted),
        )
        deleting = asyncio.create_task(delete_my_data(service, someone))
        await until_waiting(someone.database_url, 1)
        uploading.commit()
        deleted = await deleting

    assert deleted.status_code == 204
    assert not is_there(someone)
    assert s3_bucket.stored_keys() == []


@pytest.mark.usefixtures("left_boards")
@pytest.mark.parametrize("had_a_resume", [False, True])
async def test_an_upload_that_reaches_the_row_too_late_takes_its_file_back(
    service: Service, someone: Someone, s3_bucket: LocalBucket, had_a_resume: bool
) -> None:
    if had_a_resume:
        await upload(service, someone)
    else:
        await service.client.get("/me", headers=someone.headers)
    paste(someone, "quillfeather")
    with another_connection(someone.database_url) as holding:
        # The deletion stops at the board another transaction is writing, past
        # its last look at the resume's row and with the person locked.
        holding.execute(
            text("INSERT INTO left_boards VALUES ('greenhouse', 'quillfeather', now())")
        )
        deleting = asyncio.create_task(delete_my_data(service, someone))
        await until_waiting(someone.database_url, 1)
        uploading = asyncio.create_task(upload(service, someone))
        await until_waiting(someone.database_url, 2)
        assert len(s3_bucket.stored_keys()) == 1  # the late file is in, and its row is not
        holding.rollback()
        deleted, uploaded = await deleting, await uploading

    assert deleted.status_code == 204
    assert (uploaded.status_code, uploaded.json()) == (409, DELETED_MEANWHILE)
    assert not is_there(someone)
    assert s3_bucket.stored_keys() == []


async def test_a_resume_that_keeps_changing_deletes_nothing_and_says_so(
    service: Service, someone: Someone
) -> None:
    await upload(service, someone)
    deletions = 0

    async def upload_again() -> None:
        nonlocal deletions
        deletions += 1
        await upload(service, someone)

    service.app.state.resume_store = StoreWithSteps(
        service.app.state.resume_store, after=upload_again
    )

    deleted = await delete_my_data(service, someone)

    assert (deleted.status_code, deleted.json()) == (503, KEPT_CHANGING)
    assert deletions == TRIES
    assert is_there(someone)


@pytest.mark.parametrize("deadlocks", [1, TRIES])
async def test_a_deadlock_with_an_interviews_pruning_is_one_of_the_tries(
    service: Service, someone: Someone, deadlocks: int
) -> None:
    await service.client.get("/me", headers=someone.headers)
    thread = give_an_interview(someone)
    prunings: list[asyncio.Task[None]] = []

    async def prune(begun: asyncio.Event) -> None:
        """Delete from the saver's tables in its pruning's order, the reverse of the cascade's."""
        with another_connection(someone.database_url) as saver:
            # The deletion waits first and is ended first, as long as this one is slow to look.
            saver.execute(text("SET LOCAL deadlock_timeout = '10s'"))
            writes, steps = (
                text(f"DELETE FROM {table} WHERE thread_id = :thread").bindparams(thread=thread)
                for table in ("checkpoint_writes", "checkpoints")
            )
            saver.execute(writes)
            begun.set()
            await until_waiting(someone.database_url, 1)
            await asyncio.to_thread(saver.execute, steps)

    async def meet_a_pruning() -> None:
        if prunings:
            await prunings[-1]  # it has rolled back, and the next can meet the same rows
        if len(prunings) < deadlocks:
            begun = asyncio.Event()
            prunings.append(asyncio.create_task(prune(begun)))
            await begun.wait()

    service.app.state.resume_store = StoreWithSteps(
        service.app.state.resume_store, after=meet_a_pruning
    )

    deleted = await delete_my_data(service, someone)

    await asyncio.gather(*prunings)
    assert len(prunings) == deadlocks
    if deadlocks < TRIES:
        assert deleted.status_code == 204
        assert not is_there(someone)
    else:
        assert (deleted.status_code, deleted.json()) == (503, KEPT_CHANGING)
        assert is_there(someone)


async def test_a_store_that_does_not_answer_leaves_every_row_in_place(
    migrated_database_url: str, someone: Someone, closed_port: int
) -> None:
    settings = storage_settings(f"http://127.0.0.1:{closed_port}", "resumes")
    async with service_for(migrated_database_url, **settings) as service:
        await service.client.get("/me", headers=someone.headers)
        describe_a_resume(someone)
        before = someone.rows()

        deleted = await delete_my_data(service, someone)

    assert (deleted.status_code, deleted.json()) == (503, STORE_DID_NOT_ANSWER)
    assert someone.rows() == before


async def test_with_no_store_set_up_only_a_person_with_a_resume_is_refused(
    migrated_database_url: str, someone: Someone
) -> None:
    async with service_for(migrated_database_url) as service:
        await service.client.get("/me", headers=someone.headers)
        describe_a_resume(someone)
        refused = await delete_my_data(service, someone)
        assert (refused.status_code, refused.json()) == (503, STORE_NOT_SET_UP)
        assert len(someone.rows()) == 1

        run(
            someone.database_url,
            "DELETE FROM resumes WHERE person_id = :id",
            id=someone.person_id(),
        )
        assert (await delete_my_data(service, someone)).status_code == 204

    assert not is_there(someone)


async def test_two_presses_at_once_both_succeed(service: Service, someone: Someone) -> None:
    await upload(service, someone)

    answers = await asyncio.gather(
        delete_my_data(service, someone), delete_my_data(service, someone)
    )

    assert [answer.status_code for answer in answers] == [204, 204]


@dataclass
class StoreThatLosesThePerson:
    """A store whose person's data is deleted as their file arrives, and that fails after."""

    store: Any
    person: Someone
    put_answers: bool
    delete_answers: bool

    async def put(self, key: str, body: bytes | bytearray) -> None:
        await self.store.put(key, body)
        self.person.remove()
        if not self.put_answers:
            raise StoreDidNotAnswer

    async def delete(self, key: str) -> None:
        if not self.delete_answers:
            raise StoreDidNotAnswer
        await self.store.delete(key)


async def test_a_store_that_kept_a_late_file_without_answering_is_asked_to_drop_it(
    service: Service, someone: Someone, s3_bucket: LocalBucket
) -> None:
    service.app.state.resume_store = StoreThatLosesThePerson(
        service.app.state.resume_store, someone, put_answers=False, delete_answers=True
    )

    uploaded = await upload(service, someone)

    assert (uploaded.status_code, uploaded.json()) == (409, DELETED_MEANWHILE)
    assert s3_bucket.stored_keys() == []


@pytest.mark.parametrize("put_answers", [False, True])
async def test_a_late_file_that_cannot_be_taken_back_is_logged_and_not_called_gone(
    service: Service,
    someone: Someone,
    s3_bucket: LocalBucket,
    caplog: pytest.LogCaptureFixture,
    put_answers: bool,
) -> None:
    await service.client.get("/me", headers=someone.headers)
    person_id = someone.person_id()
    service.app.state.resume_store = StoreThatLosesThePerson(
        service.app.state.resume_store, someone, put_answers=put_answers, delete_answers=False
    )

    uploaded = await upload(service, someone)

    assert (uploaded.status_code, uploaded.json()) == (409, STILL_STORED)
    errors = [entry.getMessage() for entry in caplog.records if entry.levelno >= logging.ERROR]
    assert errors == [
        f"person {person_id}: their data is deleted, "
        "but a file of theirs may still be in resume storage"
    ]
    assert s3_bucket.stored_keys() == [f"resumes/{person_id}.pdf"]


def describe_a_resume(person: Someone) -> None:
    """A resume's row, as an upload leaves it."""
    run(
        person.database_url,
        "INSERT INTO resumes (person_id, object_key, size_bytes) VALUES (:person, :key, 9)",
        person=person.person_id(),
        key=person.key(),
    )


def give_an_interview(person: Someone) -> str:
    """An interview with one step saved, as its run leaves it. Gives its thread."""
    thread = f"thread-{person.person_id()}"
    for statement in (
        "INSERT INTO interviews (person_id, thread_id) VALUES (:person, :thread)",
        "INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint) "
        "VALUES (:thread, 'a', '{}')",
        "INSERT INTO checkpoint_writes (thread_id, checkpoint_id, task_id, idx, channel, blob) "
        "VALUES (:thread, 'a', 'b', 0, 'messages', '')",
    ):
        run(person.database_url, statement, person=person.person_id(), thread=thread)
    return thread


def paste(person: Someone, board: str, removed: str | None = None) -> None:
    """A link of the person's to a job on the board, removed at that moment if one is given."""
    run(
        person.database_url,
        "INSERT INTO pasted_links (person_id, source, board, external_id, removed_at) "
        "VALUES (:person, 'greenhouse', :board, '1001', CAST(:removed AS timestamptz))",
        person=person.person_id(),
        board=board,
        removed=removed,
    )


def end_of_the_day(moment: datetime) -> datetime:
    """The midnight, in UTC, that ends the day the moment is in."""
    return datetime.combine(moment.astimezone(UTC).date() + timedelta(days=1), time.min, UTC)


async def leave(service: Service, *people: Someone) -> set[datetime]:
    """Delete each one's data. Gives the end of that day, or of both when midnight passes."""
    database_url = people[0].database_url
    (before,) = run(database_url, "SELECT now() AS moment")
    for person in people:
        assert (await delete_my_data(service, person)).status_code == 204
    (after,) = run(database_url, "SELECT now() AS moment")
    return {end_of_the_day(before.moment), end_of_the_day(after.moment)}


async def test_keeps_the_boards_the_links_named_and_the_day_each_was_last_linked(
    service: Service, someone: Someone, left_boards: Callable[[], dict[tuple[str, str], Any]]
) -> None:
    await service.client.get("/me", headers=someone.headers)
    long_ago, longer_ago = "2026-03-02 00:00+00", "2026-01-02 00:00+00"
    paste(someone, "live")
    paste(someone, "live", removed=long_ago)
    # A reading since then says the settings name the board, and must go on saying so.
    paste(someone, "removed", removed=longer_ago)
    paste(someone, "removed", removed=long_ago)
    paste(someone, "left-before", removed=longer_ago)
    paste(someone, "left-later", removed=longer_ago)
    run(
        someone.database_url,
        "INSERT INTO left_boards VALUES ('greenhouse', 'left-before', '2025-12-02 00:00+00'), "
        "('greenhouse', 'left-later', '2026-02-02 00:00+00')",
    )

    today = await leave(service, someone)

    kept = left_boards()
    assert kept.pop(("greenhouse", "live")) in today
    assert {board: at for (_, board), at in kept.items()} == {
        "removed": datetime(2026, 3, 3, tzinfo=UTC),
        "left-before": datetime(2026, 1, 3, tzinfo=UTC),
        "left-later": datetime(2026, 2, 2, tzinfo=UTC),
    }


async def test_the_boards_of_one_person_are_not_told_from_anothers_of_that_day(
    service: Service, someone: Someone, left_boards: Callable[[], dict[tuple[str, str], Any]]
) -> None:
    another = Someone(someone.database_url)
    for person in (someone, another):
        await service.client.get("/me", headers=person.headers)
    for board in ("larkspur", "ottermere", "quillfeather"):
        paste(someone, board)
    paste(another, "thistledown")
    paste(someone, "removed-in-the-morning", removed="2026-03-02 09:15:31.274+00")
    paste(another, "removed-at-night", removed="2026-03-02 23:59:59.9+00")

    today = await leave(service, someone, another)

    kept = left_boards()
    removed = {
        kept.pop(("greenhouse", f"removed-{when}")) for when in ("in-the-morning", "at-night")
    }
    assert removed == {datetime(2026, 3, 3, tzinfo=UTC)}
    assert len(kept) == 4
    assert set(kept.values()) <= today
