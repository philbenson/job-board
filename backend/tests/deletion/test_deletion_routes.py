"""``DELETE /me``: what it answers, and what comes of other work of the person's beside it.

``test_deletion_reach.py`` holds what the deletion must reach.
"""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, time, timedelta
from typing import Any

import httpx
import pytest
from resume_service import A_PDF, Service, Someone, pdf_headers, service_for
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from table_rows import run
from waiting_sessions import another_connection, until_waiting

from job_board.deletion import removal
from job_board.deletion.removal import TRIES
from job_board.logging_setup import LOGGER_NAME
from job_board.web.writes_after_deletion import NOT_SAVED

NOT_DELETED = {
    "detail": "Your data is not deleted yet: something of yours was still being saved. "
    "Try again, and that finishes it."
}


@pytest.fixture
def someone(migrated_database_url: str) -> Iterator[Someone]:
    person = Someone(migrated_database_url)
    yield person
    person.remove()


@pytest.fixture
async def service(migrated_database_url: str) -> AsyncIterator[Service]:
    async with service_for(migrated_database_url) as running:
        yield running


@pytest.fixture
def left_boards(migrated_database_url: str) -> Iterator[Callable[[], dict[tuple[str, str], Any]]]:
    """The boards kept without their people; emptied after the test."""

    def read() -> dict[tuple[str, str], Any]:
        rows = run(migrated_database_url, "SELECT source, board, left_at FROM left_boards")
        return {(row.source, row.board): row.left_at for row in rows}

    yield read
    run(migrated_database_url, "DELETE FROM left_boards")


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


async def test_removes_the_person_and_their_resume_and_a_second_press_is_no_error(
    service: Service, someone: Someone
) -> None:
    assert (await upload(service, someone)).status_code == 200

    first = await delete_my_data(service, someone)
    assert (first.status_code, first.content) == (204, b"")
    assert not is_there(someone)
    assert someone.rows() == []

    second = await delete_my_data(service, someone)
    assert second.status_code == 204
    assert not is_there(someone)


async def test_a_deletion_is_logged_by_the_persons_number_alone(
    service: Service, someone: Someone, caplog: pytest.LogCaptureFixture
) -> None:
    """The log is the one way to know whom to delete again in a database put back from a backup."""
    caplog.set_level("INFO", LOGGER_NAME)
    await service.client.get("/me", headers=someone.headers)
    number = someone.person_id()

    assert (await delete_my_data(service, someone)).status_code == 204

    assert [said for said in caplog.messages if "deleted" in said] == [
        f"person {number}: data deleted"
    ]
    assert someone.clerk_user_id not in caplog.text


async def test_needs_sign_in(service: Service) -> None:
    assert (await service.client.delete("/me")).status_code == 401


async def test_a_resume_being_replaced_as_the_person_goes_is_waited_for(
    service: Service, someone: Someone
) -> None:
    """The upload replaces a row, so it locks only that row and not the person."""
    await upload(service, someone)
    with another_connection(someone.database_url) as uploading:
        uploading.execute(
            text("UPDATE resumes SET uploaded_at = clock_timestamp() WHERE person_id = :person"),
            {"person": someone.person_id()},
        )
        deleting = asyncio.create_task(delete_my_data(service, someone))
        await until_waiting(someone.database_url, uploading)
        uploading.commit()
        deleted = await deleting

    assert deleted.status_code == 204
    assert not is_there(someone)
    assert someone.rows() == []


@pytest.mark.parametrize("had_a_resume", [False, True])
async def test_an_upload_that_reaches_the_row_too_late_keeps_nothing(
    service: Service, someone: Someone, had_a_resume: bool
) -> None:
    if had_a_resume:
        await upload(service, someone)
    else:
        await service.client.get("/me", headers=someone.headers)
    with another_connection(someone.database_url) as deleting:
        deleting.execute(
            text("DELETE FROM people WHERE id = :person"), {"person": someone.person_id()}
        )
        uploading = asyncio.create_task(upload(service, someone))
        await until_waiting(someone.database_url, deleting)
        deleting.commit()
        uploaded = await uploading

    assert (uploaded.status_code, uploaded.json()) == (409, {"detail": NOT_SAVED})
    assert not is_there(someone)
    assert someone.rows() == []


@pytest.mark.parametrize("deadlocks", [1, TRIES])
async def test_a_deadlock_with_an_interviews_pruning_is_one_of_the_tries(
    service: Service, someone: Someone, deadlocks: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    await service.client.get("/me", headers=someone.headers)
    thread = give_an_interview(someone)
    prunings: list[asyncio.Task[None]] = []

    async def prune(begun: asyncio.Event) -> None:
        """Deletes from the saver's tables in its pruning's order, the reverse of the cascade's."""
        with another_connection(someone.database_url) as saver:
            # The deletion looks for a deadlock first, and so is the one ended.
            saver.execute(text("SET LOCAL deadlock_timeout = '10s'"))
            writes, steps = (
                text(f"DELETE FROM {table} WHERE thread_id = :thread").bindparams(thread=thread)
                for table in ("checkpoint_writes", "checkpoints")
            )
            saver.execute(writes)
            begun.set()
            await until_waiting(someone.database_url, saver)
            await asyncio.to_thread(saver.execute, steps)

    async def meet_a_pruning() -> None:
        if prunings:
            await prunings[-1]  # it has rolled back, and the next can meet the same rows
        if len(prunings) < deadlocks:
            begun = asyncio.Event()
            prunings.append(asyncio.create_task(prune(begun)))
            await begun.wait()

    remove_person = removal._remove_person  # noqa: SLF001 (where each try begins)

    async def after_a_pruning_begins(session: AsyncSession, person_id: int) -> bool:
        await meet_a_pruning()
        return await remove_person(session, person_id)

    monkeypatch.setattr(removal, "_remove_person", after_a_pruning_begins)

    deleted = await delete_my_data(service, someone)

    await asyncio.gather(*prunings)
    assert len(prunings) == deadlocks
    if deadlocks < TRIES:
        assert deleted.status_code == 204
        assert not is_there(someone)
    else:
        assert (deleted.status_code, deleted.json()) == (503, NOT_DELETED)
        assert is_there(someone)


async def test_two_presses_at_once_both_succeed(service: Service, someone: Someone) -> None:
    await upload(service, someone)

    answers = await asyncio.gather(
        delete_my_data(service, someone), delete_my_data(service, someone)
    )

    assert [answer.status_code for answer in answers] == [204, 204]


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
    """A link of the person's to a job on the board, removed at ``removed`` if that is given."""
    run(
        person.database_url,
        "INSERT INTO pasted_links (person_id, source, board, external_id, removed_at) "
        "VALUES (:person, 'greenhouse', :board, '1001', CAST(:removed AS timestamptz))",
        person=person.person_id(),
        board=board,
        removed=removed,
    )


def end_of_the_day(moment: datetime) -> datetime:
    return datetime.combine(moment.astimezone(UTC).date() + timedelta(days=1), time.min, UTC)


async def leave(service: Service, *people: Someone) -> set[datetime]:
    """Gives the end of that day, in UTC, or of both when midnight passes."""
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


async def test_takes_a_job_that_the_person_added_whoever_has_something_on_it(
    service: Service, someone: Someone
) -> None:
    """No request puts anything of anybody else's there, and what a fault put there goes too."""
    another = Someone(someone.database_url)
    for person in (someone, another):
        await service.client.get("/me", headers=person.headers)
    run(
        someone.database_url,
        "WITH added AS (INSERT INTO postings (person_id, source, board, external_id, title, "
        "company_name, url, first_seen_at, last_seen_at) "
        "VALUES (:owner, 'own', '', 'a-job', 'Engineer', 'Quillfeather', '', now(), now()) "
        "RETURNING id), starred AS (INSERT INTO lead_stars (person_id, posting_id) "
        "SELECT :other, id FROM added), marked AS (INSERT INTO lead_marks (person_id, posting_id, "
        "kind, lead) SELECT :other, id, 'applied', '{}' FROM added) "
        "INSERT INTO lead_writings (person_id, posting_id, kind) SELECT :other, id, 'brief' "
        "FROM added",
        owner=someone.person_id(),
        other=another.person_id(),
    )

    assert (await delete_my_data(service, someone)).status_code == 204

    assert not is_there(someone)
    assert is_there(another)
    another.remove()
