"""When a brief may be asked for, what it is written from, and what is kept of the one before."""

import asyncio
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from planted_briefs import DRAFT, RESUME, asked_for, brief_rows, lead, person_ready, save_resume
from planted_leads import Planted, Reader
from planted_questions import KEY, SERVICE_KEY, asked_before, save_key
from posting_readings import readings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.briefs.asking import (
    BRIEFS,
    AskedBrief,
    BriefOfJob,
    WrittenBrief,
    brief_of,
    end_brief,
    take_brief,
)
from job_board.briefs.brief import Brief
from job_board.briefs.limits import BRIEFS_A_DAY, STALE_AFTER
from job_board.database import make_engine, make_sessionmaker
from job_board.model_key.sealing import open_sealed
from job_board.model_runs.asking import NoneLeft, NoSuchLead, NoWorkingKey, StillRunning, end
from job_board.model_runs.checked_resume import NoCheckedResume
from job_board.scoring.batch import text_to_rate
from job_board.scoring.selection import whole_postings
from job_board.writings.store import throw_away

type Sessions = async_sessionmaker[AsyncSession]

STALE = STALE_AFTER.total_seconds() + 1
A_DAY = timedelta(hours=24).total_seconds()
EARLIER = "An earlier brief."
ON_CALL = "On call one week in three."
LONG = f"<p>{'We make maps. ' * 350}</p><p>{ON_CALL}</p><p>{'We ask for Go. ' * 280}</p>"


@pytest.fixture
def planted(migrated_database_url: str) -> Iterator[Planted]:
    plant = Planted(migrated_database_url)
    yield plant
    plant.remove()


@pytest.fixture
def reader(planted: Planted) -> Reader:
    return person_ready(planted)


@pytest.fixture
async def sessions(migrated_database_url: str) -> AsyncIterator[Sessions]:
    engine = make_engine(migrated_database_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def take(sessions: Sessions, reader: Reader, posting: int) -> AskedBrief:
    async with sessions() as session:
        return await take_brief(session, reader.id, posting)


async def of_job(sessions: Sessions, reader: Reader, posting: int) -> BriefOfJob:
    async with sessions() as session:
        shown = await brief_of(session, reader.id, posting)
    assert shown is not None
    return shown


async def shown_brief(sessions: Sessions, reader: Reader, posting: int) -> WrittenBrief:
    brief = (await of_job(sessions, reader, posting)).brief
    assert brief is not None
    return brief


async def test_a_brief_kept_by_an_earlier_version_is_still_read(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    """Written out whole, so that a new field with no default, which it lacks, fails here."""
    kept = {
        "job": ["You would build the platform."],
        "fits": [
            {
                "asked": "Go",
                "have": "You wrote Go for six years.",
                "words": "six years of Go",
                "found_in": "resume",
            }
        ],
        "gaps": [{"asked": "Kubernetes", "say": "Say it is new to you."}],
        "questions": ["Who is on call?"],
        "not_said": ["The pay."],
        "dropped": 1,
    }
    job = lead(planted, reader)
    asked_for(planted, reader, job, seconds_ago=1, document={**kept, "posting_digest": "0" * 64})

    shown = await shown_brief(sessions, reader, job)

    assert shown.model_dump(include=set(kept)) == kept


async def threw_away(sessions: Sessions, reader: Reader, posting: int, brief: int) -> bool:
    async with sessions() as session:
        done = await throw_away(session, BRIEFS, reader.id, posting, brief)
        await session.commit()
    return done


async def write(sessions: Sessions, reader: Reader, posting: int, says: str) -> int:
    """Asks for a brief whose job reads ``says``, and ends it with that."""
    asked = await take(sessions, reader, posting)
    fields = {**DRAFT, "fits": [], "job": [says], "dropped": 0}
    assert await end_brief(sessions, asked, Brief.model_validate(fields))
    return asked.id


async def test_a_brief_taken_reads_as_being_written_and_as_one_fewer_left(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader)
    before = await of_job(sessions, reader, job)
    assert (before.brief, before.running, before.failure) == (None, False, None)
    assert (before.left, before.a_day) == (BRIEFS_A_DAY, BRIEFS_A_DAY)

    asked = await take(sessions, reader, job)

    assert open_sealed(asked.key.sealed, reader.id, "anthropic", service_key=SERVICE_KEY) == KEY
    now = await of_job(sessions, reader, job)
    assert (now.brief, now.running, now.failure) == (None, True, None)
    assert (now.left, now.next_at) == (BRIEFS_A_DAY - 1, None)


async def test_a_brief_is_written_from_what_stood_as_it_was_asked_for(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader, title="Staff Engineer", says="<p>We ask for Go.</p>")

    asked = await take(sessions, reader, job)

    assert "Staff Engineer" in asked.posting
    assert "We ask for Go." in asked.posting
    assert asked.resume == RESUME
    for words in ("Harbour Engineer", "Crane rigging, 3 years", "Kubernetes"):
        assert words in asked.profile
    assert asked.skills == "- Crane rigging, 3 years"
    for words in ("We ask for Go.", "Quillfeather", "Harbour", "Crane"):
        assert words not in repr(asked)


@pytest.mark.parametrize("refused", [False, True])
async def test_without_a_working_key_nothing_is_written(
    planted: Planted, sessions: Sessions, refused: bool
) -> None:
    keyless = planted.person()
    save_resume(planted, keyless)
    if refused:
        save_key(planted, keyless, failure="rejected")
    with pytest.raises(NoWorkingKey):
        await take(sessions, keyless, lead(planted, keyless))
    assert brief_rows(planted, keyless) == []


@pytest.mark.parametrize("has_one", [False, True])
async def test_without_a_checked_resume_nothing_is_written(
    planted: Planted, sessions: Sessions, has_one: bool
) -> None:
    unready = planted.person()
    save_key(planted, unready)
    if has_one:
        save_resume(planted, unready, checked=False)
    with pytest.raises(NoCheckedResume):
        await take(sessions, unready, lead(planted, unready))
    assert brief_rows(planted, unready) == []


async def test_a_brief_is_written_from_the_readers_own_resume_and_never_a_neighbors(
    planted: Planted, sessions: Sessions
) -> None:
    """The neighbor's is saved first, so a read that named nobody would find it."""
    save_resume(planted, planted.person(), text="Harbour pilot at Example Port.")
    reader = planted.person()
    save_key(planted, reader)
    job = lead(planted, reader)
    with pytest.raises(NoCheckedResume):
        await take(sessions, reader, job)

    save_resume(planted, reader)
    assert (await take(sessions, reader, job)).resume == RESUME


async def test_a_brief_is_of_a_job_rated_for_its_person_and_no_other(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    neighbour = person_ready(planted)
    unrated, theirs = planted.posting(title="Unrated"), lead(planted, neighbour, title="Theirs")
    await write(sessions, neighbour, theirs, "Their brief.")
    for posting in (unrated, theirs, 2**62):
        with pytest.raises(NoSuchLead):
            await take(sessions, reader, posting)
        async with sessions() as session:
            assert await brief_of(session, reader.id, posting) is None
    assert brief_rows(planted, reader) == []

    closed = lead(planted, reader, title="Closed", closed=True)
    assert (await take(sessions, reader, closed)).posting_id == closed


async def test_two_briefs_at_once_make_one_run_and_one_refusal(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    jobs = [lead(planted, reader, title=title) for title in ("One", "Two")]
    results = await asyncio.gather(
        *(take(sessions, reader, job) for job in jobs), return_exceptions=True
    )
    assert sorted(type(result).__name__ for result in results) == ["AskedBrief", "StillRunning"]
    assert len(brief_rows(planted, reader)) == 1


async def test_a_question_being_answered_and_a_brief_being_written_hold_neither_back(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    asked_before(planted, reader, seconds_ago=5, finished=False)
    job = lead(planted, reader)
    assert (await take(sessions, reader, job)).posting_id == job
    assert (await of_job(sessions, reader, job)).left == BRIEFS_A_DAY - 1


async def test_a_finished_brief_takes_the_place_of_the_one_before_on_whichever_board(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    here = lead(planted, reader, title="Staff Engineer", source="greenhouse")
    there = lead(planted, reader, title="Staff Engineer", source="lever", board="other")
    another = lead(planted, reader, title="Another")
    kept = await write(sessions, reader, another, "Another's.")
    first = await write(sessions, reader, here, "The first.")

    shown = await of_job(sessions, reader, there)
    assert shown.brief is not None
    assert shown.brief.job == ["The first."]
    second = await take(sessions, reader, there)
    running = await of_job(sessions, reader, here)
    assert running.brief is not None  # until the next is finished
    assert (running.brief.job, running.running) == (["The first."], True)

    ended = Brief.model_validate({**DRAFT, "fits": [], "job": ["The second."], "dropped": 0})
    assert await end_brief(sessions, second, ended)

    assert brief_rows(planted, reader) == [
        (kept, another, "Another's.", True, None),
        (first, here, None, True, None),
        (second.id, there, "The second.", True, None),
    ]


async def test_one_that_fails_leaves_the_last_standing_and_says_so(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader)
    first = await write(sessions, reader, job, "The first.")
    second = await take(sessions, reader, job)
    await end(sessions, BRIEFS, second.id, failure="cut-off")

    shown = await of_job(sessions, reader, job)
    assert shown.brief is not None
    assert (shown.brief.job, shown.running, shown.failure) == (["The first."], False, "cut-off")

    # One that is finished only after something else had ended it changes nothing.
    late = Brief.model_validate({**DRAFT, "fits": [], "job": ["Too late."], "dropped": 0})
    assert not await end_brief(sessions, second, late)
    assert brief_rows(planted, reader) == [
        (first, job, "The first.", True, None),
        (second.id, job, None, True, "cut-off"),
    ]


async def test_asking_for_the_next_drops_what_is_empty_and_a_day_old(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    one, two = lead(planted, reader, title="One"), lead(planted, reader, title="Two")
    old = asked_for(planted, reader, one, seconds_ago=A_DAY + 60)
    asked_for(planted, reader, two, seconds_ago=A_DAY + 60, failure="declined")
    asked_for(planted, reader, two, seconds_ago=A_DAY + 60, finished=False)
    failed = asked_for(planted, reader, two, seconds_ago=60, failure="declined")
    neighbour = person_ready(planted)
    theirs = asked_for(planted, neighbour, one, seconds_ago=A_DAY + 60, failure="declined")

    asked = await take(sessions, reader, two)

    assert brief_rows(planted, reader) == [
        (old, one, EARLIER, True, None),
        (failed, two, None, True, "declined"),
        (asked.id, two, None, False, None),
    ]
    assert [row[0] for row in brief_rows(planted, neighbour)] == [theirs]


async def test_a_run_older_than_any_can_be_reads_as_interrupted_and_blocks_no_more(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader)
    alive = person_ready(planted)
    planted.score(alive, job)
    asked_for(planted, alive, job, seconds_ago=STALE - 60, finished=False)
    with pytest.raises(StillRunning):
        await take(sessions, alive, job)

    died = asked_for(planted, reader, job, seconds_ago=STALE, finished=False)
    shown = await of_job(sessions, reader, job)
    assert (shown.running, shown.failure) == (False, "interrupted")

    asked = await take(sessions, reader, job)
    assert brief_rows(planted, reader) == [
        (died, job, None, True, "interrupted"),
        (asked.id, job, None, False, None),
    ]


async def test_the_days_limit_counts_what_failed_and_what_was_thrown_away(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader)
    asked_for(planted, reader, job, seconds_ago=A_DAY + 60)  # counted no more
    asked_for(planted, reader, job, seconds_ago=A_DAY - 3600)
    for number in range(BRIEFS_A_DAY - 2):
        asked_for(planted, reader, job, seconds_ago=600 - number, failure="declined")
    last = await write(sessions, reader, job, "The last.")
    assert await threw_away(sessions, reader, job, last)

    now = await of_job(sessions, reader, job)
    assert (now.brief, now.left) == (None, 0)
    assert now.next_at is not None
    wait = now.next_at - datetime.now(UTC)
    assert timedelta(minutes=58) < wait <= timedelta(hours=1)
    with pytest.raises(NoneLeft) as refusal:
        await take(sessions, reader, job)
    assert refusal.value.next_at == now.next_at


async def test_a_brief_thrown_away_is_gone_from_every_board_and_no_other_is(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    here = lead(planted, reader, source="greenhouse")
    there = lead(planted, reader, source="lever", board="other")
    another = lead(planted, reader, title="Another")
    neighbour = person_ready(planted)
    planted.score(neighbour, here)
    mine = asked_for(planted, reader, here, seconds_ago=60)
    kept = asked_for(planted, reader, another, seconds_ago=60)
    theirs = asked_for(planted, neighbour, here, seconds_ago=60)

    assert await threw_away(sessions, reader, there, mine)

    assert brief_rows(planted, reader) == [
        (mine, here, None, True, None),
        (kept, another, EARLIER, True, None),
    ]
    assert brief_rows(planted, neighbour) == [(theirs, here, EARLIER, True, None)]
    shown = await of_job(sessions, reader, here)
    assert (shown.brief, shown.running, shown.failure) == (None, False, None)


async def test_only_the_brief_named_is_thrown_away_and_never_a_later_one(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job, another = (lead(planted, reader, title=title) for title in ("One", "Another"))
    first = await write(sessions, reader, job, "The first.")
    of_another = await write(sessions, reader, another, "Another's.")
    second = await write(sessions, reader, job, "The second.")
    stands = brief_rows(planted, reader)

    assert not await threw_away(sessions, reader, job, first)
    # A number of no brief of the job is only compared with the one that stands: below it, it
    # is answered as an earlier one, above it, as one that has gone.
    assert not await threw_away(sessions, reader, job, of_another)
    assert await threw_away(sessions, reader, another, second)
    assert await threw_away(sessions, reader, job, second + 1)
    assert brief_rows(planted, reader) == stands

    for _ in range(2):  # the second finds nothing left to do, and says the same
        assert await threw_away(sessions, reader, job, second)
    assert brief_rows(planted, reader) == [
        (first, job, None, True, None),
        (of_another, another, "Another's.", True, None),
        (second, job, None, True, None),
    ]


async def test_of_two_jobs_that_became_one_both_briefs_go_with_the_one_that_is_shown(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    one = lead(planted, reader, title="One", source="greenhouse")
    two = lead(planted, reader, title="Two", source="lever", board="other")
    await write(sessions, reader, one, "The first.")
    second = await write(sessions, reader, two, "The second.")
    planted.change(two, title="One")
    shown = await of_job(sessions, reader, one)
    assert shown.brief is not None
    assert (shown.brief.id, shown.brief.job) == (second, ["The second."])

    assert await threw_away(sessions, reader, one, second)

    assert (await of_job(sessions, reader, one)).brief is None


@pytest.mark.parametrize("died", [False, True])
async def test_why_the_next_was_not_written_goes_with_the_brief_thrown_away_and_it_still_counts(
    planted: Planted, sessions: Sessions, reader: Reader, died: bool
) -> None:
    job, another = (lead(planted, reader, title=title) for title in ("One", "Another"))
    asked_for(planted, reader, another, seconds_ago=STALE + 90, failure="declined")
    first = asked_for(planted, reader, job, seconds_ago=STALE + 60)
    asked_for(
        planted,
        reader,
        job,
        seconds_ago=STALE,
        failure=None if died else "declined",
        finished=not died,
    )
    failure = "interrupted" if died else "declined"
    assert (await of_job(sessions, reader, job)).failure == failure

    assert await threw_away(sessions, reader, job, first)

    now = await of_job(sessions, reader, job)
    assert (now.brief, now.running, now.failure) == (None, False, None)
    assert now.left == BRIEFS_A_DAY - 3
    assert (await of_job(sessions, reader, another)).failure == "declined"


async def test_a_brief_being_written_goes_on_as_the_one_before_it_is_thrown_away(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader)
    first = await write(sessions, reader, job, "The first.")
    second = await take(sessions, reader, job)

    assert await threw_away(sessions, reader, job, first)

    now = await of_job(sessions, reader, job)
    assert (now.brief, now.running) == (None, True)
    ended = Brief.model_validate({**DRAFT, "fits": [], "job": ["The second."], "dropped": 0})
    assert await end_brief(sessions, second, ended)
    assert (await of_job(sessions, reader, job)).brief is not None


async def test_a_brief_finished_as_the_one_before_it_is_thrown_away_is_left_standing(
    planted: Planted, sessions: Sessions, reader: Reader, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It ends between the look at what stands and the write that empties it."""
    job = lead(planted, reader)
    first = await write(sessions, reader, job, "The first.")
    second = await take(sessions, reader, job)
    ended = Brief.model_validate({**DRAFT, "fits": [], "job": ["The second."], "dropped": 0})

    async with sessions() as session:
        look = session.scalar

        async def look_and_be_overtaken(*arguments: Any) -> Any:
            found = await look(*arguments)
            assert await end_brief(sessions, second, ended)
            return found

        monkeypatch.setattr(session, "scalar", look_and_be_overtaken)
        assert await throw_away(session, BRIEFS, reader.id, job, first)
        await session.commit()

    shown = (await of_job(sessions, reader, job)).brief
    assert shown is not None
    assert (shown.id, shown.job) == (second.id, ["The second."])


async def test_the_last_asked_for_is_told_by_its_number_whatever_became_of_it(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job, another = (lead(planted, reader, title=title) for title in ("One", "Another"))
    assert (await of_job(sessions, reader, job)).last_asked is None

    first = await write(sessions, reader, job, "The first.")
    await write(sessions, reader, another, "Another's.")
    shown = await of_job(sessions, reader, job)
    assert shown.brief is not None
    assert (shown.brief.id, shown.last_asked) == (first, first)

    second = await take(sessions, reader, job)
    for _ in range(2):  # while it is being written, and once it has failed
        shown = await of_job(sessions, reader, job)
        assert shown.brief is not None
        assert (shown.brief.id, shown.last_asked) == (first, second.id)
        await end(sessions, BRIEFS, second.id, failure="cut-off")

    await threw_away(sessions, reader, job, first)
    assert (await of_job(sessions, reader, job)).last_asked == second.id


async def test_a_change_in_the_middle_of_a_long_posting_is_one(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    job = lead(planted, reader, says=LONG)
    asked = await take(sessions, reader, job)
    assert ON_CALL in asked.posting
    fields = {**DRAFT, "fits": [], "dropped": 0}
    assert await end_brief(sessions, asked, Brief.model_validate(fields))
    assert not (await shown_brief(sessions, reader, job)).changed

    planted.change(job, content_html=LONG.replace(ON_CALL, "No on-call work."))

    assert (await shown_brief(sessions, reader, job)).changed


async def test_a_posting_is_read_once_and_out_of_the_way_of_everyone_else(
    planted: Planted, sessions: Sessions, reader: Reader, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = lead(planted, reader, says=LONG)
    threads = readings(monkeypatch)
    asked = await take(sessions, reader, job)
    fields = {**DRAFT, "fits": [], "dropped": 0}
    assert await end_brief(sessions, asked, Brief.model_validate(fields))
    assert len(threads) == 1

    planted.change(job, content_html=LONG.replace(ON_CALL, "No on-call work."))

    assert (await shown_brief(sessions, reader, job)).changed
    assert len(threads) == 2
    assert threading.current_thread() not in threads


async def test_a_brief_written_from_a_long_posting_cut_short_is_not_changed_for_that(
    planted: Planted, sessions: Sessions, reader: Reader
) -> None:
    """Briefs were once written from what a rating reads, and are kept with a mark of that."""
    job = lead(planted, reader, says=LONG)
    async with sessions() as session:
        cut = text_to_rate((await whole_postings(session, [job]))[job])
    assert ON_CALL not in cut
    asked = await take(sessions, reader, job)
    fields = {**DRAFT, "fits": [], "dropped": 0}
    assert await end_brief(sessions, replace(asked, posting=cut), Brief.model_validate(fields))
    assert not (await shown_brief(sessions, reader, job)).changed

    planted.change(job, content_html=f"<p>Now we ask for Rust.</p>{LONG}")

    assert (await shown_brief(sessions, reader, job)).changed


@pytest.mark.parametrize(
    ("column", "value"),
    [("content_html", "<p>Now we ask for Rust.</p>"), ("title", None), ("pay_summary", "$90,000")],
)
async def test_a_brief_says_when_the_posting_has_changed_since(
    planted: Planted, sessions: Sessions, reader: Reader, column: str, value: str | None
) -> None:
    job = lead(planted, reader, title="Staff Engineer", says="<p>We ask for Go.</p>")
    await write(sessions, reader, job, "The first.")
    # Read again by the fetcher, laid out anew, and every word a model is sent is as it was.
    planted.change(
        job,
        last_seen_at=datetime.now(UTC),
        url="https://boards.example.com/jobs/2",
        content_html='<div class="text">We ask for <b>Go</b>.</div>',
    )
    unchanged = (await of_job(sessions, reader, job)).brief
    assert unchanged is not None
    assert not unchanged.changed

    planted.change(job, **{column: value or "Staff engineer"})

    shown = (await of_job(sessions, reader, job)).brief
    assert shown is not None
    assert shown.changed
