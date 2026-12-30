"""What becomes of an answer whose reader is slow, or stops reading, through uvicorn itself.

The server runs the protocol the image's command names, so a command that no
longer names the limit, or an upgrade that no longer calls it, fails here.
"""

import asyncio
import re
import socket
import sys
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

import pytest
import uvicorn
from repository_paths import REPOSITORY
from starlette.types import Receive, Scope, Send

from job_board import unread_answers

DOCKERFILE = REPOSITORY / "Dockerfile"
LIMIT = 0.5  # seconds, in place of the service's own
LARGE_ANSWER = 3_000_000


async def answers(scope: Scope, _receive: Receive, send: Send) -> None:
    size = int(scope["path"].removeprefix("/"))
    length = (b"content-length", str(size).encode())
    await send({"type": "http.response.start", "status": 200, "headers": [length]})
    await send({"type": "http.response.body", "body": b"x" * size})


def protocol_of_the_image() -> str:
    """What the image's command gives uvicorn as ``--http``, or uvicorn's own choice without it."""
    [command] = re.findall(r"^CMD .*exec uvicorn .*$", DOCKERFILE.read_text(), re.MULTILINE)
    named = re.search(r" --http (\S+)", command)
    return named[1] if named else "auto"


async def comes_true(condition: Callable[[], bool], within: float) -> bool:
    for _ in range(round(within / 0.01)):
        if condition():
            return True
        await asyncio.sleep(0.01)
    return condition()


@asynccontextmanager
async def serving() -> AsyncIterator[uvicorn.Server]:
    config = uvicorn.Config(
        answers,
        http=protocol_of_the_image(),
        port=0,
        lifespan="off",
        log_config=None,
        timeout_keep_alive=1,
        timeout_graceful_shutdown=1,
    )
    server = uvicorn.Server(config)
    running = asyncio.create_task(server.serve())
    assert await comes_true(lambda: server.started, within=5)
    try:
        yield server
    finally:
        server.should_exit = True
        await running


@dataclass
class Reader:
    """The one connection to the server, seen from both ends."""

    end: socket.socket
    transport: asyncio.Transport  # the server's end

    async def ask(self, size: int, *headers: str) -> None:
        lines = [f"GET /{size} HTTP/1.1", "host: test", *headers, "", ""]
        await asyncio.get_running_loop().sock_sendall(self.end, "\r\n".join(lines).encode())

    async def read(self, most: int) -> int:
        """How many bytes came, none once the server has ended the connection."""
        try:
            return len(await asyncio.get_running_loop().sock_recv(self.end, most))
        except ConnectionResetError:
            return 0

    async def read_some(self, most: int) -> int:
        """Fails once the connection has ended: a loop that waits for more would never stop."""
        some = await self.read(most)
        assert some, "ended by the service"
        return some

    async def read_until_more_is_sent(self) -> int:
        """Makes enough room that the service gives up some of what it holds."""
        size = 0
        held = self.left_in_the_service()
        while self.left_in_the_service() == held:
            size += await self.read_some(65_536)
            await asyncio.sleep(0.001)
        return size

    async def read_the_rest(self) -> int:
        size = 0
        while some := await self.read(65_536):
            size += some
        return size

    def left_in_the_service(self) -> int:
        return self.transport.get_write_buffer_size()


@asynccontextmanager
async def connected(
    server: uvicorn.Server, system_keeps: int = 65_536, reader_keeps: int = 65_536
) -> AsyncIterator[Reader]:
    """A connection of which each end's own system keeps about so many bytes not yet taken."""
    [listening] = server.servers[0].sockets
    with socket.socket() as end:
        end.setblocking(False)
        end.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, reader_keeps)
        if sys.platform == "linux":
            # As on a network. Within one computer a packet holds 64 KB, and Linux
            # asks for more only once there is room for a whole one.
            end.setsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1460)
        await asyncio.get_running_loop().sock_connect(end, listening.getsockname())
        assert await comes_true(lambda: bool(server.server_state.connections), within=5)
        [connection] = server.server_state.connections
        transport = connection.transport
        transport.get_extra_info("socket").setsockopt(
            socket.SOL_SOCKET, socket.SO_SNDBUF, system_keeps
        )
        yield Reader(end, transport)


async def all_gone(server: uvicorn.Server, within: float) -> bool:
    return await comes_true(lambda: not server.server_state.connections, within)


async def all_answered(server: uvicorn.Server, asked: int) -> bool:
    state = server.server_state
    return await comes_true(lambda: state.total_requests == asked and not state.tasks, within=5)


@pytest.fixture(autouse=True)
async def no_wait_ends_out_of_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop's clock never passes the next wait that is due.

    While a busy computer holds this process up, a reader's shorter wait and the service's
    limit both come to their end, and the loop then ends them in one go: the service would
    drop a reader who has had no turn to read. Here a halt takes the clock no further than the
    first of them.
    """
    loop = asyncio.get_running_loop()
    own_clock, held_up = loop.time, 0.0

    def time_of_the_loop() -> float:
        nonlocal held_up
        now = own_clock() - held_up
        due: list[float] = [
            wait.when()
            for wait in loop._scheduled  # type: ignore[attr-defined]  # noqa: SLF001 (none public)
            if not wait.cancelled()
        ]
        late = max(0.0, now - min(due, default=now))
        held_up += late
        return now - late

    monkeypatch.setattr(loop, "time", time_of_the_loop)


@pytest.fixture(autouse=True)
def short_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(unread_answers, "LONGEST_STILL_SECONDS", LIMIT)


HEADERS = [(), ("connection: close",)]


@pytest.mark.parametrize("headers", HEADERS)
@pytest.mark.parametrize("too_much_to_hold", [65_536, 2 * LARGE_ANSWER])
async def test_an_answer_nobody_reads_is_dropped_with_its_connection(
    too_much_to_hold: int, headers: tuple[str, ...]
) -> None:
    # With the smaller amount the transport tells the server to pause. With the larger
    # it never does, as for an answer of a few kilobytes, and only the closing waits.
    async with serving() as server, connected(server) as reader:
        reader.transport.set_write_buffer_limits(too_much_to_hold)
        await reader.ask(LARGE_ANSWER, *headers)
        await asyncio.sleep(LIMIT / 2)
        assert reader.left_in_the_service() > LARGE_ANSWER / 2

        # A second for the server's own limit on an idle connection, then the limit.
        assert await all_gone(server, within=1 + 3 * LIMIT)
        assert not server.server_state.tasks


@pytest.mark.parametrize("headers", HEADERS)
async def test_a_reader_who_stops_near_the_end_is_dropped_too(headers: tuple[str, ...]) -> None:
    little = 1_500_000  # more than the systems still take over once the reading has stopped
    async with serving() as server, connected(server) as reader:
        reader.transport.set_write_buffer_limits(high=2 * little, low=little)
        await reader.ask(LARGE_ANSWER, *headers)
        while reader.left_in_the_service() > little or not reader.left_in_the_service():
            await reader.read_some(4096)
            await asyncio.sleep(0.001)  # what was read makes room for more
        await asyncio.sleep(LIMIT / 2)
        assert reader.left_in_the_service()

        assert await all_gone(server, within=1 + 3 * LIMIT)


async def test_small_answers_still_held_are_dropped_though_a_next_request_was_begun() -> None:
    async with serving() as server, connected(server) as reader:
        _, asks_for_a_pause = reader.transport.get_write_buffer_limits()
        asked = 0
        while reader.left_in_the_service() < asks_for_a_pause / 2:
            asked += 1
            await reader.ask(10_000)
            assert await all_answered(server, asked)
        assert reader.left_in_the_service() < asks_for_a_pause
        # Any byte ends uvicorn's own limit on an idle connection.
        await asyncio.get_running_loop().sock_sendall(reader.end, b"G")

        assert await all_gone(server, within=1 + 3 * LIMIT)


@pytest.mark.parametrize("system_keeps", [65_536, 400_000])
async def test_a_slow_reader_gets_the_whole_answer(system_keeps: int) -> None:
    # Bytes leave the service in steps, and each step has to take less than the limit.
    # On macOS one is about 260 KB, whatever the reader's system may keep. On Linux it is
    # at most about that much, so little is kept. There the service's own part stays the
    # same until a third of what its system keeps has been read, which with the larger
    # amount and this speed takes longer than the limit, so the system's part has to count.
    each_time, answer = (25_000, 6_000_000) if sys.platform == "darwin" else (4_000, 1_500_000)
    async with serving() as server, connected(server, system_keeps, 16_384) as reader:
        await reader.ask(answer, "connection: close")
        size = await reader.read(1) + await reader.read_until_more_is_sent()
        started = time.monotonic()
        while time.monotonic() - started < 6 * LIMIT:
            size += await reader.read(each_time)
            await asyncio.sleep(0.025)
        assert reader.left_in_the_service(), f"ended after {size} bytes"
        size += await reader.read_the_rest()

    assert size > answer  # the answer and its headers


async def test_a_reader_who_goes_on_just_before_the_limit_gets_the_whole_answer() -> None:
    async with serving() as server, connected(server) as reader:
        await reader.ask(LARGE_ANSWER, "connection: close")
        size = await reader.read(1)
        for _ in range(5):
            size += await reader.read_until_more_is_sent()
            await asyncio.sleep(0.9 * LIMIT)
        assert reader.left_in_the_service()
        size += await reader.read_the_rest()

    assert size > LARGE_ANSWER


async def test_a_reader_who_waits_before_each_of_several_answers_gets_them_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two answers can leave the same number of bytes, and then look like one that stands
    # still. How many the systems take varies, so here every answer leaves the same number.
    monkeypatch.setattr(
        unread_answers, "untaken", lambda transport: min(transport.get_write_buffer_size(), 1)
    )
    async with serving() as server, connected(server) as reader:
        for _ in range(4):
            await reader.ask(LARGE_ANSWER)
            await asyncio.sleep(0.7 * LIMIT)
            size = 0
            while size < LARGE_ANSWER:
                size += await reader.read_some(65_536)


async def test_a_connection_whose_answer_was_read_is_kept_for_another() -> None:
    async with serving() as server, connected(server) as reader:
        await reader.ask(10)
        assert await reader.read(65_536)
        assert not await all_gone(server, within=0.8)  # longer than the limit
