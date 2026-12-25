"""The service's environment, which holds its secrets, is out of its children's reach.

Each case runs in processes of its own, since a process that has closed its
memory cannot be told apart from the tests' own afterwards.
"""

import ctypes
import errno
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from settings_for_tests import make_settings

from job_board import app as app_module
from job_board.process_memory import close_own_memory

SECRET = "not-a-real-secret"
# A parent with a secret in its environment, and a child of it with none that
# tries to read the parent's.
PARENT = """
import os, subprocess, sys
{first}
child = "import os; print(open(f'/proc/{{os.getppid()}}/environ', 'rb').read())"
command = [sys.executable, "-I", "-c", child]
answer = subprocess.run(command, env={{}}, capture_output=True, text=True)
print(answer.stdout, answer.stderr)
"""


def childs_answer(first: str) -> str:
    return subprocess.run(
        [sys.executable, "-c", PARENT.format(first=first)],
        env={**os.environ, "A_SECRET": SECRET},
        capture_output=True,
        text=True,
        check=True,
    ).stdout


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux shows a process's environment")
def test_a_child_cannot_read_the_environment_of_a_parent_that_closed_its_memory() -> None:
    assert SECRET in childs_answer("")  # what a child reads otherwise

    refused = childs_answer(
        "from job_board.process_memory import close_own_memory; close_own_memory()"
    )

    assert SECRET not in refused
    assert "PermissionError" in refused


def test_closing_it_does_nothing_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("job_board.process_memory.sys.platform", "darwin")
    monkeypatch.setattr("job_board.process_memory.ctypes.CDLL", None)  # a call would raise

    close_own_memory()


def test_a_refusal_is_logged_and_nothing_is_raised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refusing(_name: None, *, use_errno: bool) -> SimpleNamespace:
        ctypes.set_errno(errno.EPERM)
        return SimpleNamespace(prctl=lambda *_: -1)

    monkeypatch.setattr("job_board.process_memory.sys.platform", "linux")
    monkeypatch.setattr("job_board.process_memory.ctypes.CDLL", refusing)

    close_own_memory()

    assert [(entry.levelname, entry.getMessage()) for entry in caplog.records] == [
        (
            "WARNING",
            f"the service's memory stays readable to its own user: {os.strerror(errno.EPERM)}",
        )
    ]


async def test_the_service_closes_its_memory_as_it_starts(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[bool] = []
    monkeypatch.setattr(app_module, "close_own_memory", lambda: closed.append(True))
    app = app_module.create_app(make_settings(database_url=database_url))
    assert closed == []

    async with app.router.lifespan_context(app):
        assert closed == [True]
