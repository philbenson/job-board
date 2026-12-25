"""Keeps the tests on this computer.

A look-up of any other computer, or a connection to one, is refused and written
down. The refusal alone would not do: the service answers one as it answers a
company that is down, so a test that expects a failure passes on it.

It is an audit hook of Python's, which a test cannot take off, and which sees
what a library written in C asks through Python's sockets. What it does not see:

- a connection the PostgreSQL driver makes to a number, by its own C library;
- a look-up by ``socket.gethostbyaddr`` or ``socket.getnameinfo``;
- any program but Python, and a Python started with ``-I``, as the reader of
  resumes is. ``each_program/sitecustomize.py`` puts the others behind it.
"""

import ipaddress
import socket
import sys
from contextlib import suppress

_LOOK_UPS = ("socket.getaddrinfo", "socket.gethostbyname")
_SENDS = ("socket.connect", "socket.sendto", "socket.sendmsg")

_reached_for: list[str] = []


class AnotherComputer(OSError):
    """An ``OSError``, so a client meets it as it would meet a network that is down."""


def refuse_every_other_computer(but: str | None = None) -> None:
    """From now on, for as long as this process lives.

    ``but`` is the server of the tests' databases, which may be elsewhere.
    """
    allowed = set()
    if but is not None and not _is_this_computer(but):
        with suppress(OSError):  # one that is not found is told of when it is used
            allowed = {but, *(str(found[4][0]) for found in socket.getaddrinfo(but, None))}

    def refuse(event: str, given: tuple[object, ...]) -> None:
        if event in _LOOK_UPS:
            host = given[0]
        elif event in _SENDS and isinstance(given[1], tuple):  # else a socket file, or no address
            host = given[1][0]
        else:
            return
        name = host.decode() if isinstance(host, bytes) else str(host or "")
        if name not in allowed and not _is_this_computer(name):
            _reached_for.append(name)
            raise AnotherComputer(f"the tests reach this computer alone, not {name}")

    sys.addaudithook(refuse)


def reached_for() -> list[str]:
    """Every computer refused since this was last asked."""
    refused = _reached_for.copy()
    _reached_for.clear()
    return refused


def _is_this_computer(host: str) -> bool:
    if host.lower() in ("", "localhost"):
        return True
    try:
        number = ipaddress.ip_address(host)
    except ValueError:
        return False
    return number.is_loopback or number.is_unspecified
