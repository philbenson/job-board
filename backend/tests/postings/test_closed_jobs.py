"""The jobs that have closed on every board where they stood: which are listed, and once each."""

from datetime import timedelta

import pytest
from planted_jobs import FIRST, SECOND, START, THIRD, Jobs
from planted_jobs import jobs as jobs

FOUND = START + timedelta(days=30, hours=12)


def day(number: int) -> timedelta:
    return timedelta(days=number)


async def test_a_job_is_listed_as_closed_once_no_board_has_it_open(jobs: Jobs) -> None:
    person = await jobs.person()
    first, second = await jobs.posting(FIRST), await jobs.posting(SECOND)
    await jobs.rate(person, first, 4)
    assert await jobs.leads(person, closed=True) == []

    # The other board still has it, and reads the rating.
    await jobs.close(first, at=START + day(9))
    assert await jobs.leads(person) == [(second, 4)]
    assert await jobs.leads(person, closed=True) == []

    await jobs.close(second, at=START + day(8))
    assert await jobs.leads(person) == []
    # One row for the job: the posting that closed last, whichever of them was rated.
    assert await jobs.leads(person, closed=True) == [(first, 4)]
    await jobs.close(second, at=START + day(10))
    assert await jobs.leads(person, closed=True) == [(second, 4)]
    assert await jobs.theirs_to_act_on(person, [first, second]) == [first, second]


async def test_two_openings_on_one_board_are_one_closed_job(jobs: Jobs) -> None:
    person = await jobs.person()
    earlier, later = await jobs.posting(FIRST), await jobs.posting(FIRST)
    await jobs.rate(person, earlier, 5)
    await jobs.rate(person, later, 2)
    await jobs.close(earlier, at=START + day(3))
    assert await jobs.leads(person, closed=True) == []

    await jobs.close(later, at=START + day(4))

    assert await jobs.leads(person, closed=True) == [(later, 2)]


async def test_a_posting_listed_again_and_not_rated_yet_holds_its_job_open(jobs: Jobs) -> None:
    person, other = await jobs.person(), await jobs.person()
    first = await jobs.posting(FIRST)
    for reader in (person, other):
        await jobs.rate(reader, first, 4)
    await jobs.close(first)
    again = await jobs.posting(THIRD, seen=START + day(90), named=False)
    await jobs.link(other, again)

    assert await jobs.to_rate(other) == [again]
    assert await jobs.leads(other, closed=True) == []
    # Only the other's link names that board, so to this person the job has closed.
    assert await jobs.leads(person, closed=True) == [(first, 4)]


async def test_the_last_to_close_is_passed_over_when_it_was_never_theirs(jobs: Jobs) -> None:
    person = await jobs.person()
    first = await jobs.posting(FIRST)
    await jobs.rate(person, first, 4)
    await jobs.close(first)
    # Listed months later, and closed before anybody rated it: not a twin, so with no rating
    # to read. Nothing could be done with it.
    again = await jobs.posting(THIRD, seen=START + day(90))
    await jobs.close(again, at=START + day(95))

    assert await jobs.leads(person, closed=True) == [(first, 4)]
    assert await jobs.theirs_to_act_on(person, [first, again]) == [first]


async def test_a_closed_job_that_was_never_a_lead_or_is_marked_is_not_listed(jobs: Jobs) -> None:
    person = await jobs.person()
    unrated = await jobs.posting(FIRST, title="Writer")
    unreadable = await jobs.posting(FIRST, title="One")
    await jobs.rate(person, unreadable, None)
    marked, copy = await jobs.posting(FIRST), await jobs.posting(SECOND)
    await jobs.rate(person, marked, 4)
    for posting in (unrated, unreadable, marked, copy):
        await jobs.close(posting)
    assert len(await jobs.leads(person, closed=True)) == 1

    await jobs.mark(person, copy)

    assert await jobs.leads(person, closed=True) == []


async def test_a_job_rated_for_them_stays_in_the_list_once_its_board_counts_no_more(
    jobs: Jobs,
) -> None:
    person, other = await jobs.person(), await jobs.person()
    rated = await jobs.posting(FIRST, named=False)
    # Another person's link alone brought this copy, which closed last.
    copy = await jobs.posting(SECOND, named=False)
    await jobs.link(other, copy)
    await jobs.rate(person, rated, 4)
    await jobs.close(rated)
    assert await jobs.leads(person, closed=True) == [(rated, 4)]

    await jobs.close(copy, at=START + day(20))

    assert await jobs.leads(person, closed=True) == [(rated, 4)]


@pytest.mark.parametrize("score", [4, None], ids=["rated", "never rated"])
async def test_an_open_job_of_ones_own_that_gives_way_to_a_closed_posting_is_among_the_closed(
    jobs: Jobs, score: int | None
) -> None:
    person, other = await jobs.person(), await jobs.person()
    added = await jobs.added(person, found=FOUND)
    if score is not None:
        await jobs.rate(person, added, score)
    assert await jobs.leads(person) == [(added, score)]

    # In neither list it would be out of reach, since the person never closed their own.
    listed = await jobs.posting(FIRST)
    await jobs.close(listed, at=FOUND + day(5))

    assert await jobs.leads(person) == []
    assert await jobs.leads(person, closed=True) == [(listed, score)]
    assert await jobs.theirs_to_act_on(person, [listed]) == [listed]
    assert await jobs.leads(other, closed=True) == []


@pytest.mark.parametrize("score", [4, None], ids=["rated", "never rated"])
async def test_a_job_that_the_person_closed_is_among_their_closed_ones_alone(
    jobs: Jobs, score: int | None
) -> None:
    person, other = await jobs.person(), await jobs.person()
    added = await jobs.added(person, found=FOUND)
    if score is not None:
        await jobs.rate(person, added, score)
    await jobs.close(added, at=FOUND + day(5))

    assert await jobs.leads(person, closed=True) == [(added, score)]
    assert await jobs.leads(other, closed=True) == []

    # A board that lists it has it open, whatever the person said of their own.
    listed = await jobs.posting(FIRST)
    assert await jobs.leads(person) == [(listed, score)]
    assert await jobs.leads(person, closed=True) == []

    # Their own gives way among the closed too, though it closed later.
    await jobs.close(listed, at=FOUND + day(2))
    assert await jobs.leads(person, closed=True) == [(listed, score)]


async def test_a_job_that_two_people_added_is_shown_to_each_by_their_own(jobs: Jobs) -> None:
    person, other = await jobs.person(), await jobs.person()
    added, others = await jobs.added(person, found=FOUND), await jobs.added(other, found=FOUND)
    await jobs.close(added, at=FOUND + day(5))
    await jobs.close(others, at=FOUND + day(9))

    assert await jobs.leads(person, closed=True) == [(added, None)]
    assert await jobs.leads(other, closed=True) == [(others, None)]


async def test_a_job_that_a_person_added_is_not_shown_by_a_board_only_another_linked(
    jobs: Jobs,
) -> None:
    person, other = await jobs.person(), await jobs.person()
    added = await jobs.added(person, found=FOUND)
    await jobs.close(added, at=FOUND + day(5))
    linked = await jobs.posting(SECOND, named=False)
    await jobs.link(other, linked)
    await jobs.close(linked, at=FOUND + day(9))

    assert await jobs.leads(person, closed=True) == [(added, None)]


async def test_a_posting_that_closed_before_the_day_a_job_was_found_is_another_opening(
    jobs: Jobs,
) -> None:
    person = await jobs.person()
    before = await jobs.posting(FIRST)
    await jobs.close(before, at=FOUND - day(20))
    added = await jobs.added(person, found=FOUND)
    assert await jobs.leads(person, closed=True) == []

    await jobs.close(added, at=FOUND + day(1))

    assert await jobs.leads(person, closed=True) == [(added, None)]
