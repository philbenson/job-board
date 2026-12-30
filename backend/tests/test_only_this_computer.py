"""The guard that keeps every other test on this computer.

The names end in ``.invalid``, which no server has, and the number is one kept
for examples, so nothing is reached even where the guard fails.
"""

import asyncio
import os
import socket
import subprocess
import sys

import httpx
import pytest
from only_this_computer import AnotherComputer, reached_for

SOMEBODY_ELSES = "192.0.2.1"


async def test_a_company_asked_by_name_is_refused_and_told_of() -> None:
    # The client's own error, which a test that expects a failure would take for one.
    with pytest.raises(httpx.ConnectError, match=r"company\.invalid"):
        async with httpx.AsyncClient(trust_env=False) as client:
            await client.get("https://company.invalid")
    assert reached_for() == ["company.invalid"]


async def test_a_company_asked_by_number_is_refused_and_told_of() -> None:
    with pytest.raises(AnotherComputer, match=SOMEBODY_ELSES):
        await asyncio.open_connection(SOMEBODY_ELSES, 443)
    with socket.socket(type=socket.SOCK_DGRAM) as sender, pytest.raises(AnotherComputer):
        sender.sendto(b"trace", (SOMEBODY_ELSES, 443))
    assert reached_for() == [SOMEBODY_ELSES, SOMEBODY_ELSES]


def test_what_was_told_of_once_is_not_held_against_the_next_test() -> None:
    with pytest.raises(AnotherComputer):
        socket.getaddrinfo(b"company.invalid", 443)
    assert reached_for() == ["company.invalid"]
    assert reached_for() == []


def test_this_computer_is_never_refused(closed_port: int) -> None:
    for name in ("localhost", "127.0.0.1", "::1"):
        assert socket.getaddrinfo(name, closed_port)
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", closed_port))
    assert reached_for() == []


def test_a_program_a_test_starts_is_refused_as_well() -> None:
    asks = "import socket; socket.getaddrinfo('company.invalid', 443)"
    finished = subprocess.run(
        [sys.executable, "-c", asks],
        env={"PYTHONPATH": os.environ["PYTHONPATH"]},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "AnotherComputer: the tests reach this computer alone, not company.invalid" in (
        finished.stderr
    )
