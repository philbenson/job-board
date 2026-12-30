"""One preview judged at a time, a few waiting, and the place held until its thread has ended."""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from job_board.title_filters.preview_turns import PreviewBusy, PreviewTurns

OURS = "job_board.title_filters.preview_turns"


class Judging:
    """Work that ends when the test says, and counts how much of it ran at once."""

    def __init__(self) -> None:
        self.let_go = threading.Event()
        self._began = threading.Event()
        self.begun = 0
        self.at_once = 0
        self.most_at_once = 0
        self._counting = threading.Lock()

    def __call__(self) -> str:
        with self._counting:
            self.begun += 1
            self.at_once += 1
            self.most_at_once = max(self.most_at_once, self.at_once)
        self._began.set()
        try:
            assert self.let_go.wait(10), "the test never let the judging go"
        finally:
            with self._counting:
                self.at_once -= 1
        return "judged"

    async def begins(self) -> None:
        assert await asyncio.to_thread(self._began.wait, 5)


@pytest.fixture
async def judging() -> AsyncIterator[Judging]:
    work = Judging()
    yield work
    work.let_go.set()  # so a failed test leaves no thread waiting


async def started(turns: PreviewTurns, judging: Judging, *people: str) -> list[asyncio.Task[str]]:
    """A preview being judged for the first of ``people``, and one waiting for each other."""
    first = asyncio.create_task(turns.judged(people[0], judging))
    await judging.begins()
    rest = [asyncio.create_task(turns.judged(person, judging)) for person in people[1:]]
    await asyncio.sleep(0.05)  # each takes its place in the wait
    return [first, *rest]


async def freed(turns: PreviewTurns, *people: str) -> None:
    """Waits until every place is free, by taking a turn for each of ``people`` at once."""
    async with asyncio.timeout(5):
        answers = await asyncio.gather(*(turns.judged(person, lambda: "free") for person in people))
    assert answers == ["free"] * len(people)


async def test_one_is_judged_at_a_time_and_the_waiting_ones_follow(judging: Judging) -> None:
    previews = await started(PreviewTurns(), judging, "first", "second", "third")
    assert judging.begun == 1

    judging.let_go.set()

    assert await asyncio.gather(*previews) == ["judged"] * 3
    assert judging.most_at_once == 1


async def test_a_preview_past_the_ones_waiting_is_refused_at_once(
    judging: Judging, caplog: pytest.LogCaptureFixture
) -> None:
    turns = PreviewTurns()
    previews = await started(turns, judging, "first", "second", "third")

    with caplog.at_level(logging.WARNING, logger=OURS), pytest.raises(PreviewBusy):
        async with asyncio.timeout(1):
            await turns.judged("fourth", judging)

    assert caplog.messages == ["filter preview refused as busy: 2 previews already wait for a turn"]
    judging.let_go.set()
    assert await asyncio.gather(*previews) == ["judged"] * 3
    await freed(turns, "first", "second", "third")


async def test_a_person_has_one_preview_judged_or_waiting(
    judging: Judging, caplog: pytest.LogCaptureFixture
) -> None:
    turns = PreviewTurns()
    previews = await started(turns, judging, "first", "second")

    with caplog.at_level(logging.WARNING, logger=OURS):
        for person in ("first", "second"):
            with pytest.raises(PreviewBusy):
                async with asyncio.timeout(1):
                    await turns.judged(person, judging)

    refused = "filter preview refused as busy: that person's preview is already judged or waiting"
    assert caplog.messages == [refused] * 2
    judging.let_go.set()
    assert await asyncio.gather(*previews) == ["judged"] * 2


async def test_a_preview_given_no_turn_within_the_wait_is_refused(
    judging: Judging, caplog: pytest.LogCaptureFixture
) -> None:
    turns = PreviewTurns(turn_wait_seconds=0.1)
    [judged] = await started(turns, judging, "first")

    with caplog.at_level(logging.WARNING, logger=OURS), pytest.raises(PreviewBusy):
        async with asyncio.timeout(1):
            await turns.judged("second", judging)

    assert caplog.messages == ["filter preview refused as busy: no turn came within 0.1 seconds"]
    judging.let_go.set()
    assert await judged == "judged"
    await freed(turns, "first", "second", "third")


async def test_a_cancelled_preview_holds_its_place_until_its_thread_has_ended(
    judging: Judging,
) -> None:
    turns = PreviewTurns(waiting_previews=0)
    [cancelled] = await started(turns, judging, "first")

    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled

    assert judging.at_once == 1  # nothing stops a thread
    for person in ("first", "second"):
        with pytest.raises(PreviewBusy):
            async with asyncio.timeout(1):
                await turns.judged(person, judging)

    judging.let_go.set()
    running = None
    async with asyncio.timeout(5):
        while running is None:
            try:
                running = await turns.judged("first", lambda: judging.at_once)
            except PreviewBusy:
                await asyncio.sleep(0.005)
    assert running == 0  # the place came free only once the cancelled one's thread had ended


async def test_a_preview_cancelled_while_it_waits_gives_its_place_back(judging: Judging) -> None:
    turns = PreviewTurns(waiting_previews=1)
    judged, waits = await started(turns, judging, "first", "second")

    waits.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waits

    again = asyncio.create_task(turns.judged("second", judging))
    await asyncio.sleep(0.05)
    assert not again.done()
    judging.let_go.set()
    assert (await judged, await again) == ("judged", "judged")
    assert judging.begun == 2  # the cancelled one never ran


async def test_judging_that_fails_gives_its_place_back() -> None:
    turns = PreviewTurns(waiting_previews=0)

    def fails() -> str:
        raise ValueError("no")

    with pytest.raises(ValueError, match="no"):
        await turns.judged("first", fails)

    await freed(turns, "first")


async def test_a_thread_that_cannot_start_gives_its_place_back() -> None:
    turns = PreviewTurns(waiting_previews=0)
    closed = ThreadPoolExecutor(1)
    closed.shutdown()
    loop = asyncio.get_running_loop()
    loop.set_default_executor(closed)
    with pytest.raises(RuntimeError):
        await turns.judged("first", lambda: "judged")

    loop.set_default_executor(ThreadPoolExecutor(1))
    await freed(turns, "first")
