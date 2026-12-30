"""Which posting a pasted address names, read from its text alone.

Invariant: nothing here, or anywhere in the service, asks for an address a
person pasted. The address is matched whole against the forms below, and all
that is kept of it is which source, which board and which posting. The fetcher
builds every address it asks for itself, from those and its own fixed hosts.

The address is matched whole, by patterns written here: the scheme, a host out
of a fixed list, and the path that host's source writes. No URL parser takes it
apart: one drops tabs and line breaks, and different ones disagree about where
a host ends. Only the query string and the fragment are cut off first, since
neither says which job it is.

Where each form comes from, read from each source's public boards in December
2026:

- Greenhouse writes ``job-boards.greenhouse.io/<board>/jobs/<number>``, and
  ``boards.greenhouse.io`` redirects there. Its European boards have the same
  two hosts under ``eu.greenhouse.io``, and the same one API answers for them.
- Lever writes ``jobs.lever.co/<site>/<id>``, with ``/apply`` for the form. Its
  European sites, on ``jobs.eu.lever.co``, are refused by name: the fetcher asks
  Lever's main API alone, which does not know them, and where it knows the same
  name it can be another company.
- Ashby writes ``jobs.ashbyhq.com/<name>/<id>``, with ``/application`` for the
  form.

Greenhouse and Ashby answer a board's name in any letter case, so it is kept in
lower case and two spellings are one board. Lever does not: a name or an id in
another case names nothing there.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from job_board.table_codes import LinkSource

RefusalReason = Literal["too-long", "employer-page", "european-lever", "not-a-job-address"]

# Longer than any job's address with the tracking a campaign adds to it.
LONGEST_ADDRESS = 2048

# A board's name as the fetcher's settings take one, by ``boardName`` in
# fetcher/internal/settings/settings.go: a test compares them. No name begins with
# a dot, so none is "." or "..", and it stays one segment of the address the
# fetcher asks for. The fetcher does not check a link's board again.
BOARD = r"(?P<board>[A-Za-z0-9][A-Za-z0-9._-]{0,99})"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# A Greenhouse number, positive and without leading zeros, so one job has one spelling.
NUMBER = r"[1-9][0-9]{0,18}"


class AddressRefused(Exception):
    """The pasted text does not name a posting; only why, never the text."""

    def __init__(self, reason: RefusalReason) -> None:
        super().__init__(reason)
        self.reason: RefusalReason = reason


@dataclass(frozen=True)
class PostingAddress:
    """One posting on one board of one source, as the postings table names it."""

    source: LinkSource
    board: str
    external_id: str


@dataclass(frozen=True)
class _Form:
    """One source's job address: its exact hosts, and the path after them."""

    source: LinkSource
    hosts: tuple[str, ...]
    path: re.Pattern[str]
    fold: Callable[[str], str]


def _as_written(text: str) -> str:
    return text


FORMS = (
    _Form(
        "greenhouse",
        (
            "boards.greenhouse.io",
            "job-boards.greenhouse.io",
            "boards.eu.greenhouse.io",
            "job-boards.eu.greenhouse.io",
        ),
        re.compile(rf"/{BOARD}/jobs/(?P<id>{NUMBER})/?"),
        str.lower,
    ),
    _Form(
        "lever",
        ("jobs.lever.co",),
        re.compile(rf"/{BOARD}/(?P<id>{UUID})(?:/apply)?/?"),
        _as_written,
    ),
    _Form(
        "ashby",
        ("jobs.ashbyhq.com",),
        re.compile(rf"/{BOARD}/(?P<id>(?i:{UUID}))(?:/application)?/?"),
        str.lower,
    ),
)
BY_HOST = {host: form for form in FORMS for host in form.hosts}
EUROPEAN_LEVER = "jobs.eu.lever.co"

SCHEME_HOST_PATH = re.compile(r"https://([^/]*)(.*)", re.IGNORECASE | re.DOTALL)
# An employer's own page showing one of its Greenhouse jobs names it by number alone.
GREENHOUSE_NUMBER = re.compile(r"[?&]gh_jid=[0-9]")


def read_address(pasted: str) -> PostingAddress:
    """The posting ``pasted`` names, or ``AddressRefused`` saying why it names none."""
    if len(pasted) > LONGEST_ADDRESS:
        raise AddressRefused("too-long")
    text = pasted.strip()
    address = re.split(r"[?#]", text, maxsplit=1)[0]
    # ASCII alone, so no letter that folds to another can pass for part of a host.
    found = SCHEME_HOST_PATH.fullmatch(address) if address.isascii() else None
    host = found[1].lower() if found is not None else None
    if host == EUROPEAN_LEVER:
        raise AddressRefused("european-lever")
    form = BY_HOST.get(host) if host is not None else None
    if found is None or form is None:
        employer = GREENHOUSE_NUMBER.search(text) is not None
        raise AddressRefused("employer-page" if employer else "not-a-job-address")
    named = form.path.fullmatch(found[2])
    if named is None:
        raise AddressRefused("not-a-job-address")
    return PostingAddress(form.source, form.fold(named["board"]), form.fold(named["id"]))
