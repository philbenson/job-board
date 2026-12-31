"""A job that one person added: rated and listed for them alone, until a board lists it."""

from datetime import datetime, timedelta

import pytest
from planted_jobs import A_MOMENT, FIRST, SECOND, START, THIRD, Batch, Jobs
from planted_jobs import jobs as jobs
from sqlalchemy.ext.asyncio import create_async_engine

THE_DAY = START + timedelta(days=30)
FOUND = THE_DAY + timedelta(hours=12)


@pytest.mark.parametrize("rated", [True, False], ids=["rated", "never rated"])
async def test_a_marked_job_stays_away_once_a_board_lists_it_and_once_it_is_reworded(
    jobs: Jobs, rated: bool
) -> None:
    person = await jobs.person()
    added = await jobs.added(person)
    assert await jobs.to_rate(person) == [added]
    if rated:
        await jobs.rate(person, added, 4)
        assert await jobs.leads(person) == [(added, 4)]
    await jobs.mark(person, added, "applied")

    listed = await jobs.posting(FIRST, seen=START + timedelta(days=3))
    assert (await jobs.leads(person), await jobs.to_rate(person)) == ([], [])

    # Nothing but their words ties the two.
    await jobs.reword(listed, "Data Engineer, Platform")
    assert await jobs.to_rate(person) == [listed]
    await jobs.reword(added, "Data Engineer, Platform")
    assert (await jobs.leads(person), await jobs.to_rate(person)) == ([], [])


async def test_a_job_is_rated_and_listed_for_who_added_it_and_changes_nothing_for_another(
    jobs: Jobs,
) -> None:
    person, other = await jobs.person(), await jobs.person()
    added = await jobs.added(person, found=FOUND)
    assert (await jobs.to_rate(person), await jobs.to_rate(other)) == ([added], [])
    theirs = await jobs.added(other, title="Writer")
    assert (await jobs.to_rate(person), await jobs.to_rate(other)) == ([added], [theirs])
    await jobs.rate(person, added, 4)
    assert await jobs.leads(person) == [(added, 4)]
    assert await jobs.leads(other) == [(theirs, None)]

    # Last seen long before the job was added, so it would be stale beside that one.
    listed = await jobs.posting(FIRST)
    left = {row.posting_id: row.fresh for row in await jobs.still_to_rate(other)}
    assert left == {theirs: True, listed: True}
    await jobs.rate(other, listed, 5)
    assert await jobs.leads(other) == [(listed, 5), (theirs, None)]


@pytest.mark.parametrize(
    ("closed", "gives_way"),
    [(None, True), (THE_DAY, True), (THE_DAY - A_MOMENT, False)],
    ids=["open", "closed as the day it was found began", "closed a moment before that day"],
)
async def test_it_gives_way_to_a_posting_that_a_board_had_open_on_the_day_it_was_found(
    jobs: Jobs, closed: datetime | None, gives_way: bool
) -> None:
    person = await jobs.person()
    # Last seen long before the other was found: if the two were compared, it would be stale.
    listed = await jobs.posting(FIRST)
    added = await jobs.added(person, found=FOUND)
    if closed is not None:
        await jobs.close(listed, at=closed)
    left = [added] if not gives_way else [listed] if closed is None else []

    assert [(row.posting_id, row.fresh) for row in await jobs.still_to_rate(person)] == [
        (posting, True) for posting in left
    ]
    assert await jobs.to_rate(person) == left

    await jobs.rate(person, added, 4)
    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(posting, 4) for posting in left]


async def test_the_day_it_was_found_is_a_day_in_utc(jobs: Jobs, module_database_url: str) -> None:
    person = await jobs.person()
    await jobs.added(person, found=FOUND)
    await jobs.close(await jobs.posting(FIRST), at=THE_DAY)

    # There the next day has begun when it is noon in UTC.
    abroad = create_async_engine(
        module_database_url, connect_args={"options": "-c timezone=Pacific/Auckland"}
    )
    left = await Jobs(abroad).still_to_rate(person)
    await abroad.dispose()
    assert left == []


async def test_it_reads_the_rating_of_a_posting_that_closed_just_before_it_was_found(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    listed = await jobs.posting(FIRST)
    await jobs.rate(person, listed, 5)
    await jobs.close(listed, at=THE_DAY - A_MOMENT)
    added = await jobs.added(person, found=FOUND)

    assert await jobs.to_rate(person) == []
    assert await jobs.leads(person) == [(added, 5)]


async def test_it_gives_way_to_a_board_that_only_links_name_once_the_person_links_it(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    listed = await jobs.posting(FIRST, named=False)
    added = await jobs.added(person)
    assert await jobs.to_rate(person) == [added]
    await jobs.rate(person, added, 4)
    assert await jobs.leads(person) == [(added, 4)]

    await jobs.link(person, listed)

    assert await jobs.leads(person) == [(listed, 4)]
    assert await jobs.to_rate(person) == []


@pytest.mark.parametrize("waits", [False, True], ids=["unreadable answer", "waits a day"])
async def test_it_is_rated_when_the_boards_posting_cannot_be_which_then_shows_that_rating(
    jobs: Jobs, waits: bool
) -> None:
    person = await jobs.person()
    listed = await jobs.posting(FIRST)
    if waits:
        await jobs.make_wait(person, listed)
    else:
        await jobs.rate(person, listed, None)
    assert await jobs.to_rate(person) == []

    added = await jobs.added(person, found=FOUND)
    assert await jobs.to_rate(person) == [added]
    await jobs.rate(person, added, 4)
    assert (await jobs.to_rate(person), await jobs.leads(person)) == ([], [(listed, 4)])


async def test_it_is_not_rated_when_another_board_has_the_job_to_rate_or_none_would_show_it(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    unreadable = await jobs.posting(FIRST)
    await jobs.rate(person, unreadable, None)
    added = await jobs.added(person, found=FOUND)
    another = await jobs.posting(SECOND)
    assert await jobs.to_rate(person) == [another]

    await jobs.close(another, at=FOUND)
    assert await jobs.to_rate(person) == [added]
    await jobs.close(unreadable, at=FOUND)
    assert await jobs.to_rate(person) == []


@pytest.mark.parametrize(
    "linked", [None, 0, 1], ids=["no link", "to the older opening", "to the newer opening"]
)
async def test_a_job_added_asks_for_one_opening_the_newest_unless_a_link_names_another(
    jobs: Jobs, linked: int | None
) -> None:
    person = await jobs.person()
    await jobs.added(person, title="Chef")
    openings = [
        await jobs.posting(FIRST, title="Chef", published=START + timedelta(days=days))
        for days in (0, 1)
    ]
    # The newest of all, on a board that is not the one picked.
    await jobs.posting(SECOND, title="Chef", published=START + timedelta(days=2))
    if linked is not None:
        await jobs.link(person, openings[linked])
    asked_for = openings[1 if linked is None else linked]

    # The other opening is judged as any posting is, in this batch and in the next.
    assert await jobs.batch(person) == Batch([asked_for], 1, [])
    await jobs.rate(person, asked_for, 4)
    assert await jobs.batch(person) == Batch([], 1, [])


async def test_a_job_added_twice_is_asked_for_once_with_the_text_given_last(jobs: Jobs) -> None:
    person = await jobs.person()
    await jobs.added(person, title="Chef", found=START)
    last = await jobs.added(person, title="Chef", found=START + timedelta(days=1))

    assert await jobs.batch(person) == Batch([last], 1, [])
    await jobs.rate(person, last, 4)
    assert (await jobs.batch(person), await jobs.leads(person)) == (Batch([], 1, []), [(last, 4)])


async def test_a_job_added_asks_for_the_next_opening_when_the_one_rated_has_closed(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    await jobs.added(person, title="Chef")
    rated = await jobs.posting(FIRST, title="Chef")
    await jobs.rate(person, rated, 4)
    await jobs.close(rated)
    again = await jobs.posting(FIRST, title="Chef", seen=THE_DAY)

    assert await jobs.leads(person) == [(again, None)]
    assert await jobs.to_rate(person) == [again]


async def test_a_job_that_nobody_rated_is_listed_for_who_added_it_alone_until_it_is_marked(
    jobs: Jobs,
) -> None:
    person, other = await jobs.person(), await jobs.person()
    added = await jobs.added(person, with_text=False)
    assert (await jobs.leads(person), await jobs.leads(other)) == ([(added, None)], [])

    listed = await jobs.posting(FIRST)
    assert (await jobs.leads(person), await jobs.leads(other)) == ([(listed, None)], [])
    # What the person had said of the one goes on covering the job on the other.
    await jobs.mark(person, added)
    assert await jobs.leads(person) == []


async def test_a_posting_that_the_search_leaves_out_is_listed_once_its_job_is_added_and_still_named(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    listed = await jobs.posting(FIRST, title="Data Engineer Intern")
    dropped = Batch([], 0, [listed])
    assert (await jobs.batch(person), await jobs.leads(person)) == (dropped, [])

    await jobs.added(person, title="Data Engineer Intern", with_text=False)

    assert (await jobs.batch(person), await jobs.leads(person)) == (dropped, [(listed, None)])


async def test_a_job_that_nobody_rated_is_one_lead_whatever_boards_and_openings_it_has(
    jobs: Jobs,
) -> None:
    person, other = await jobs.person(), await jobs.person()
    await jobs.added(person, found=START, with_text=False)
    await jobs.added(person, found=FOUND, with_text=False)
    # Only somebody else links to that board.
    await jobs.link(other, await jobs.posting(("ashby", "aaa"), named=False))
    # Nobody has read this board since: the job may have closed there.
    await jobs.posting(FIRST, last_seen=START)
    seen = START + timedelta(days=9)
    older, newer = [
        await jobs.posting(SECOND, published=START + timedelta(days=days), last_seen=seen)
        for days in (0, 1)
    ]
    await jobs.posting(THIRD, published=START + timedelta(days=5), last_seen=seen)

    assert await jobs.leads(person) == [(newer, None)]
    await jobs.close(newer)
    assert await jobs.leads(person) == [(older, None)]


async def test_a_job_with_a_rating_on_one_board_or_opening_is_not_listed_for_another(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    await jobs.added(person)
    opening, rated = [await jobs.posting(SECOND) for _ in range(2)]
    copy = await jobs.posting(FIRST)
    await jobs.rate(person, rated, 2)
    assert await jobs.leads(person) == [(rated, 2)]

    await jobs.close(rated)
    # The copy reads the rating, and the second opening on the board that closed has none.
    assert await jobs.leads(person) == [(copy, 2)]
    await jobs.close(copy)
    assert await jobs.leads(person) == [(opening, None)]


@pytest.mark.parametrize("rated", [False, True], ids=["never rated", "rated"])
async def test_a_boards_posting_is_theirs_to_act_on_when_it_is_the_job_they_added(
    jobs: Jobs, rated: bool
) -> None:
    person, other = await jobs.person(), await jobs.person()
    added = await jobs.added(person, found=FOUND)
    if rated:
        await jobs.rate(person, added, 4)
    listed, closed, closed_before = [await jobs.posting(FIRST) for _ in range(3)]
    await jobs.close(closed, at=THE_DAY)
    await jobs.close(closed_before, at=THE_DAY - A_MOMENT)
    linked_by_another = await jobs.posting(SECOND, named=False)
    await jobs.link(other, linked_by_another)
    postings = [added, listed, closed, closed_before, linked_by_another]

    assert await jobs.theirs_to_act_on(person, postings) == [added, listed, closed]
    assert await jobs.theirs_to_act_on(other, postings) == []

    await jobs.close(added, at=FOUND + timedelta(days=1))
    assert await jobs.theirs_to_act_on(person, postings) == [added, listed, closed]


@pytest.mark.parametrize(
    ("title", "is_dropped"),
    [("Chef", False), ("Data Engineer Intern", True)],
    ids=["outside the search", "dropped by a check"],
)
async def test_a_job_with_its_text_is_rated_whatever_the_search_and_the_checks_say(
    jobs: Jobs, title: str, is_dropped: bool
) -> None:
    person, no_text, closed, other = [await jobs.person() for _ in range(4)]
    added = await jobs.added(person, title=title)
    await jobs.added(no_text, title=title, with_text=False)
    await jobs.close(await jobs.added(closed, title=title))
    nothing = Batch([], 0, [])

    assert await jobs.batch(person) == Batch([added], 0, [])
    assert await jobs.batch(no_text) == nothing
    assert await jobs.still_to_rate(no_text) == []

    # The board's posting takes the place of the one added, and its copy is in no count either.
    listed = [await jobs.posting(on, title=title) for on in (FIRST, SECOND)]
    judged = Batch([], 0, listed) if is_dropped else Batch([], len(listed), [])

    assert await jobs.batch(person) == Batch([listed[0]], 0, [])
    for one in (no_text, closed, other):
        assert await jobs.batch(one) == judged
