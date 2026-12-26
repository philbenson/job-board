"""Reading a resume's text, in a child process the service limits and checks.

A PDF is a program of sorts: a hostile one can inflate a stream to gigabytes,
nest objects until a parser runs out of stack, or loop. So the service never
parses one itself. It starts ``job_board.resumes.text_child`` with nothing in
its environment, hands it the file and limits on processor time and memory,
waits at most ``wall_seconds``, and kills it past that.

One reading runs at a time, so a burst of uploads queues rather than
multiplying the memory taken, and the queue is bounded too. An upload takes a
place before any of its file is read and keeps it until its text is: there are a
few places, a person has one at a time, and with none left the upload is refused
as busy. So a burst holds at most a few files in memory, those still arriving
among them. The wait for a turn has an end as well. It is outside the wall
clock, which bounds the reading alone. A child that cannot be started is a
refusal as busy too: the service is short of something, nothing is learned of
the file, and a failed reading would take the place of an earlier resume's text.

The child's answer is checked as though anyone had written it: it must be one
JSON object of exactly the state and the text, no longer than the longest
answer the cap allows, with text the rules would leave unchanged. Anything
else, an exit that is not clean, or a reading past its time is a reading that
failed, logged by kind and never with the text.
"""

import asyncio
import json
import logging
import signal
import sys
from collections.abc import Hashable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from job_board.resumes.text_rules import (
    FEWEST_LETTERS,
    MAX_RESUME_TEXT_LENGTH,
    Reading,
    cleaned,
    letters_shown,
)
from job_board.resumes.upload import MAX_RESUME_BYTES

logger = logging.getLogger(__name__)

FAILED = Reading("failed", None)
# Four bytes is the most UTF-8 spends on a character, and two the most JSON
# escaping spends on one the rules keep; 64 holds the keys, the state and the
# punctuation around them.
LONGEST_ANSWER_BYTES = 64 + 4 * MAX_RESUME_TEXT_LENGTH
CHUNK_BYTES = 64 * 1024
# Uploads that may arrive or wait beside the one being read. Each holds up to
# 5 MB meanwhile, so this bounds what a burst holds; two lets a few people
# uploading at once each get a turn.
WAITING_READINGS = 2
# How long an upload waits for its turn: a reading at its longest, so one
# waiting behind it still gets one.
TURN_WAIT_SECONDS = 15


class ReadingBusy(Exception):
    """Refused: no place, one already for this person, no turn, or no child started."""


def _answer_of(answer: bytes) -> Reading | None:
    """The reading the child's answer gives, or None if the parent cannot vouch for it."""
    try:
        value = json.loads(answer)
    # Brackets nested deep enough, within the answer's bound, run the parser
    # out of stack, which it raises as RecursionError rather than ValueError.
    except ValueError, RecursionError:
        return None
    if not isinstance(value, dict) or value.keys() != {"state", "text"}:
        return None
    state, text = value["state"], value["text"]
    if state == "none_found" and text is None:
        return Reading("none_found", None)
    if (
        state in ("found", "cut")
        and isinstance(text, str)
        and 0 < len(text) <= MAX_RESUME_TEXT_LENGTH
        and letters_shown(text) >= FEWEST_LETTERS
        and cleaned(text) == text
    ):
        return Reading(state, text)
    return None


async def _send(stdin: asyncio.StreamWriter, file: bytes | bytearray) -> None:
    # A child that ends before it reads the whole file breaks the pipe; its
    # exit says what happened, so the broken pipe says nothing more.
    try:
        stdin.write(file)
        await stdin.drain()
        stdin.close()
        await stdin.wait_closed()
    except BrokenPipeError, ConnectionResetError:
        pass


async def _bounded(stdout: asyncio.StreamReader) -> bytes | None:
    """All the child writes, or None once it writes past the longest answer."""
    answer = bytearray()
    while chunk := await stdout.read(CHUNK_BYTES):
        answer += chunk
        if len(answer) > LONGEST_ANSWER_BYTES:
            return None
    return bytes(answer)


def _busy(bound: str) -> ReadingBusy:
    logger.warning("resume refused as busy: %s", bound)
    return ReadingBusy(bound)


def _ending(code: int) -> str:
    if code >= 0:
        return f"exited with code {code}"
    try:
        return f"ended by signal {signal.Signals(-code).name}"
    except ValueError:
        return f"ended by signal {-code}"


@dataclass
class ResumeTextReader:
    """Reads resumes' text one at a time, each in a child process under these limits.

    Invariant: a person is in ``_people`` exactly while an upload of theirs has
    a place, and there are never more than ``waiting_readings`` and one of them.
    However the upload ends, its place is given back.
    """

    command: Sequence[str] = (sys.executable, "-I", "-m", "job_board.resumes.text_child")
    wall_seconds: float = 15  # a long resume reads in under a second
    cpu_seconds: int = 10
    # The service holds each provider's client beside this, in one allowance of memory:
    # render.yaml has the sum, as it was measured. What it refuses is a page of more than
    # some 200,000 drawn curves, a file of nearly 4 MB, which is not expected of a resume.
    address_space_bytes: int = 208 * 1024 * 1024
    waiting_readings: int = WAITING_READINGS
    turn_wait_seconds: float = TURN_WAIT_SECONDS
    one_at_a_time: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(1))
    _people: set[Hashable] = field(default_factory=set, init=False)

    @contextmanager
    def place(self, person: Hashable) -> Iterator[None]:
        """Holds a place for one upload of this person's, from before its file arrives.

        Raises ``ReadingBusy``, logged with the bound that refused it, where
        they have one already or none is left.
        """
        if person in self._people:
            raise _busy("that person has an upload under way")
        places = self.waiting_readings + 1
        if len(self._people) >= places:
            raise _busy(f"{places} uploads are under way")
        self._people.add(person)
        try:
            yield
        finally:
            self._people.remove(person)

    async def read(self, file: bytes | bytearray) -> Reading:
        """The file's text and what reading it gave; ``failed`` for a reading that went wrong.

        It waits for its turn first. Raises ``ReadingBusy``, logged, when none
        came in time, or when the reading could not be started.
        """
        try:
            async with asyncio.timeout(self.turn_wait_seconds):
                await self.one_at_a_time.acquire()
        except TimeoutError:
            raise _busy(f"no turn came within {self.turn_wait_seconds} seconds") from None
        try:
            async with asyncio.timeout(self.wall_seconds):
                return await self._read(file)
        except TimeoutError:
            logger.warning(
                "resume text reading did not finish within %s seconds", self.wall_seconds
            )
            return FAILED
        finally:
            self.one_at_a_time.release()

    async def _read(self, file: bytes | bytearray) -> Reading:
        limits = (self.cpu_seconds, self.address_space_bytes, MAX_RESUME_BYTES)
        try:
            child = await asyncio.create_subprocess_exec(
                *self.command,
                *map(str, limits),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env={},
            )
        except OSError as error:  # such as no memory, or no process, to spare
            raise _busy(f"the reading could not be started: {error.strerror}") from None
        assert child.stdin is not None and child.stdout is not None
        sending = asyncio.create_task(_send(child.stdin, file))
        try:
            answer = await _bounded(child.stdout)
            if answer is None:
                logger.warning(
                    "resume text reading answered more than %d bytes", LONGEST_ANSWER_BYTES
                )
                return FAILED
            code = await child.wait()
        finally:
            # A timeout, a cancel or an answer past its bound leaves the child
            # running: it is killed and waited for, so none outlives its reading.
            if child.returncode is None:
                child.kill()
                await child.wait()
            sending.cancel()
            await asyncio.gather(sending, return_exceptions=True)
        if code != 0:
            logger.warning("resume text reading %s", _ending(code))
            return FAILED
        reading = _answer_of(answer)
        if reading is None:
            logger.warning("resume text reading answered in the wrong shape")
            return FAILED
        return reading
