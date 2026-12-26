"""When a resume may be cut for a job, what it is written from, and what becomes of its changes."""

import asyncio
import threading
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime

import pytest
from planted_briefs import lead, person_ready, save_resume
from planted_leads import Planted, Reader
from planted_questions import save_key
from planted_resumes import AS_TEXT, DRAFT, OWN, kept_resumes, one_line
from posting_readings import readings
from profile_requests import run
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from waiting_sessions import another_connection, until_waiting

from job_board.briefs.asking import BRIEFS, take_brief
from job_board.database import make_engine, make_sessionmaker
from job_board.on_request.checked_resume import NoCheckedResume
from job_board.on_request.taking import end
from job_board.tailoring.asking import (
    RESUMES,
    AskedResume,
    AsShown,
    ChangedSince,
    ResumeOfJob,
    WrittenResume,
    end_resume,
    resume_of,
    take_resume,
)
from job_board.tailoring.editing import (
    NextUnderWay,
    NotAsShown,
    save_edit,
    throw_resume_away,
)
from job_board.tailoring.limits import RESUMES_A_DAY
from job_board.tailoring.tailored import tailored
from job_board.writings import finish

type Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@pytest.fixture
def reader(planted: Planted) -> Reader:
    return person_ready(planted)


@pytest.fixture
def job(planted: Planted, reader: Reader) -> int:
    return lead(planted, reader)


@pytest.fixture
async def sessions(migrated_database_url: str) -> AsyncIterator[Sessions]:
    engine = make_engine(migrated_database_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def take(
    sessions: Sessions, reader: Reader, posting: int, shown: AsShown | None = None
) -> AskedResume:
    async with sessions() as session:
        return await take_resume(session, reader.id, posting, shown)


async def of_job(sessions: Sessions, reader: Reader, posting: int) -> ResumeOfJob:
    async with sessions() as session:
        shown = await resume_of(session, reader.id, posting)
    assert shown is not None
    return shown


async def standing(sessions: Sessions, reader: Reader, posting: int) -> WrittenResume:
    resume = (await of_job(sessions, reader, posting)).resume
    assert resume is not None
    return resume


async def write(sessions: Sessions, reader: Reader, posting: int, **fields: object) -> AsShown:
    """Asks for one, ends it with the draft, and gives which one a page then shows."""
    asked = await take(sessions, reader, posting)
    assert await end_resume(sessions, asked, tailored({**DRAFT, **fields}, asked.own))
    return AsShown(resume=asked.id, edits=0)


async def save(
    sessions: Sessions, reader: Reader, posting: int, shown: AsShown, text: str | None
) -> AsShown:
    """Saves their own text, and gives what a page then shows."""
    async with sessions() as session:
        await save_edit(session, reader.id, posting, shown, text)
        await session.commit()
    return AsShown(resume=shown.resume, edits=shown.edits + 1)


async def throw_away(sessions: Sessions, reader: Reader, posting: int, shown: AsShown) -> None:
    async with sessions() as session:
        await throw_resume_away(session, reader.id, posting, shown)
        await session.commit()


async def test_one_is_written_from_the_lines_checked_and_the_posting_and_nothing_else(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader, title="Staff Engineer", says="<p>We ask for Go.</p>")

    asked = await take(sessions, reader, job)

    assert asked.own == OWN
    assert "Staff Engineer" in asked.posting
    assert "We ask for Go." in asked.posting
    for words in ("We ask for Go.", "Quillfeather"):
        assert words not in repr(asked)
    now = await of_job(sessions, reader, job)
    assert (now.resume, now.running, now.last_asked) == (None, True, asked.id)
    assert (now.left, now.a_day) == (RESUMES_A_DAY - 1, RESUMES_A_DAY)


async def test_a_long_posting_is_read_with_its_middle(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    middle = "You keep the cranes of three harbors running."
    long = f"<p>{'We make maps. ' * 350}</p><p>{middle}</p><p>{'We ask for Go. ' * 280}</p>"

    asked = await take(sessions, reader, lead(planted, reader, says=long))

    assert middle in asked.posting


async def test_a_posting_is_read_out_of_the_way_of_everyone_else(
    sessions: Sessions, reader: Reader, job: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads = readings(monkeypatch)
    await take(sessions, reader, job)
    assert len(threads) == 1
    assert threading.current_thread() not in threads


async def test_without_a_checked_resume_there_is_nothing_to_cut(
    planted: Planted, sessions: Sessions
) -> None:
    unready = planted.person()
    save_key(planted, unready)
    save_resume(planted, unready, checked=False)

    with pytest.raises(NoCheckedResume):
        await take(sessions, unready, lead(planted, unready))

    assert kept_resumes(planted, unready) == []


async def test_what_was_written_is_read_with_the_lines_it_rests_on_and_as_text(
    planted: Planted, sessions: Sessions, reader: Reader, job: int
) -> None:
    shown = await write(sessions, reader, job)
    asked = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
    earlier = "UPDATE lead_writings SET asked_at = :asked WHERE id = :id"
    run(planted.database_url, earlier, asked=asked, id=shown.resume)

    resume = await standing(sessions, reader, job)

    assert (resume.id, resume.source, resume.contact) == (shown.resume, OWN, [1])
    first = resume.sections[0].lines[0]
    assert (first.text, first.rests_on, first.own_words) == ("Led a team of eight.", [3], False)
    assert (resume.text, resume.edited, resume.edits) == (AS_TEXT, None, 0)
    assert resume.resume_read_at == asked  # when it was read, not when it was written


async def test_a_brief_and_a_resume_of_one_job_hold_neither_back_nor_empty_the_other(
    planted: Planted, sessions: Sessions, reader: Reader, job: int
) -> None:
    await write(sessions, reader, job)
    async with sessions() as session:
        brief = await take_brief(session, reader.id, job)
    asked = await take(sessions, reader, job)

    assert await finish(sessions, BRIEFS, brief.id, reader.id, job, {"a": "brief"})

    assert (await of_job(sessions, reader, job)).running
    assert (await standing(sessions, reader, job)).text == AS_TEXT
    assert await end_resume(sessions, asked, tailored(DRAFT, asked.own))
    kept = run(
        planted.database_url,
        "SELECT kind, id FROM lead_writings "
        "WHERE person_id = :person AND document IS NOT NULL ORDER BY kind",
        person=reader.id,
    )
    assert [tuple(row) for row in kept] == [("brief", brief.id), ("resume", asked.id)]


@pytest.mark.parametrize(
    ("becomes", "changed"),
    [
        ("text", False),
        ("'Mara  Quill' || chr(10) || substr(text, 12)", False),
        ("text || ' And in Rust.'", True),
    ],
)
async def test_it_says_when_the_text_of_the_resume_is_another_by_now(
    planted: Planted, sessions: Sessions, reader: Reader, job: int, becomes: str, changed: bool
) -> None:
    await write(sessions, reader, job)

    run(
        planted.database_url,
        f"UPDATE resumes SET text = {becomes}, uploaded_at = now() WHERE person_id = :p",
        p=reader.id,
    )

    resume = await standing(sessions, reader, job)
    assert (resume.changed, resume.source) == (changed, OWN)


@pytest.mark.parametrize(
    "becomes",
    [
        "DELETE FROM resumes WHERE person_id = :p",
        "UPDATE resumes SET text_checked_at = NULL WHERE person_id = :p",
    ],
    ids=["removed", "not checked"],
)
async def test_it_says_so_too_when_there_is_no_text_they_checked_any_more(
    planted: Planted, sessions: Sessions, reader: Reader, job: int, becomes: str
) -> None:
    await write(sessions, reader, job)

    run(planted.database_url, becomes, p=reader.id)

    assert (await standing(sessions, reader, job)).changed


# The person's own changes


async def test_their_own_text_is_kept_beside_what_was_written_until_they_go_back_to_it(
    planted: Planted, sessions: Sessions, reader: Reader, job: int
) -> None:
    shown = await write(sessions, reader, job)
    elsewhere = lead(planted, reader)  # the same job, on another board

    edited = await save(sessions, reader, elsewhere, shown, "Mara Quill, who knows Rust")

    resume = await standing(sessions, reader, job)
    assert (resume.edited, resume.edits) == ("Mara Quill, who knows Rust", 1)
    assert (resume.text, resume.id) == (AS_TEXT, shown.resume)
    assert (await of_job(sessions, reader, job)).left == RESUMES_A_DAY - 1

    await save(sessions, reader, job, edited, None)

    resume = await standing(sessions, reader, job)
    assert (resume.edited, resume.edits, resume.text) == (None, 2, AS_TEXT)


async def test_a_save_is_refused_for_one_that_does_not_stand_as_the_page_shows_it(
    planted: Planted, sessions: Sessions, reader: Reader, job: int
) -> None:
    before = await write(sessions, reader, job)
    first = await write(sessions, reader, job, sections=one_line("Led a team.", 3))
    second = await save(sessions, reader, job, first, "Mine")
    neighbour = person_ready(planted)
    planted.score(neighbour, job)
    theirs = await write(sessions, neighbour, job)
    of_none = AsShown(resume=second.resume, edits=second.edits + 1)

    for shown in (before, first, of_none, theirs):
        with pytest.raises(NotAsShown):
            await save(sessions, reader, job, shown, "Another tab's")
    with pytest.raises(NotAsShown):
        await save(sessions, reader, lead(planted, reader, title="Another job"), second, "x")

    resume = await standing(sessions, reader, job)
    assert (resume.edited, resume.edits) == ("Mine", 1)
    assert (await standing(sessions, neighbour, job)).edited is None

    await throw_away(sessions, reader, job, second)
    with pytest.raises(NotAsShown):
        await save(sessions, reader, job, second, "Mine")


async def test_nothing_is_saved_into_one_that_is_about_to_be_replaced(
    sessions: Sessions, reader: Reader, job: int
) -> None:
    shown = await write(sessions, reader, job)
    asked = await take(sessions, reader, job)

    with pytest.raises(NextUnderWay):
        await save(sessions, reader, job, shown, "Mine")

    assert await end(sessions, RESUMES, asked.id, failure="timed-out")
    await save(sessions, reader, job, shown, "Mine")
    assert (await standing(sessions, reader, job)).edited == "Mine"


async def test_a_save_that_waits_for_the_next_one_to_be_kept_is_refused(
    planted: Planted, sessions: Sessions, reader: Reader, job: int
) -> None:
    shown = await write(sessions, reader, job)
    with another_connection(planted.database_url) as finishing:
        finishing.execute(
            text("UPDATE lead_writings SET document = NULL WHERE id = :id"), {"id": shown.resume}
        )
        saving = asyncio.create_task(save(sessions, reader, job, shown, "Mine"))
        await until_waiting(planted.database_url, finishing)
        finishing.commit()

    with pytest.raises(NotAsShown):
        await saving

    assert (await of_job(sessions, reader, job)).resume is None


async def test_one_changed_in_another_tab_is_not_thrown_away_by_a_page_that_does_not_show_it(
    planted: Planted, sessions: Sessions, reader: Reader, job: int
) -> None:
    before = await write(sessions, reader, job)
    first = await write(sessions, reader, job)
    second = await save(sessions, reader, job, first, "Mine")

    for shown in (first, before):
        with pytest.raises(NotAsShown):
            await throw_away(sessions, reader, job, shown)
    assert (await standing(sessions, reader, job)).edited == "Mine"

    for _ in range(2):  # the second time there is none, which is what was asked for
        await throw_away(sessions, reader, job, second)
        assert (await of_job(sessions, reader, job)).resume is None


async def test_the_next_is_asked_for_over_their_changes_only_by_a_page_that_shows_them(
    sessions: Sessions, reader: Reader, job: int
) -> None:
    first = await write(sessions, reader, job)
    second = await save(sessions, reader, job, first, "Mine")

    for shown in (None, first, AsShown(resume=first.resume - 1, edits=1)):
        with pytest.raises(ChangedSince):
            await take(sessions, reader, job, shown)
    assert (await of_job(sessions, reader, job)).left == RESUMES_A_DAY - 1

    asked = await take(sessions, reader, job, second)
    assert await end(sessions, RESUMES, asked.id, failure="timed-out")
    assert (await standing(sessions, reader, job)).edited == "Mine"

    unedited = await save(sessions, reader, job, second, None)
    await take(sessions, reader, job)  # with nothing of theirs in it, any page may
    assert unedited.edits == 2
