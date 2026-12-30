"""Marking a lead, taking the mark back and listing the marks, and a lead as a mark keeps it."""

from typing import Any

import httpx
from planted_leads import Reader


async def mark(
    client: httpx.AsyncClient, reader: Reader, posting: int, body: dict[str, Any]
) -> httpx.Response:
    return await client.put(f"/marks/{posting}", json=body, headers=reader.headers)


async def undo(
    client: httpx.AsyncClient, reader: Reader, posting: int, marked_at: str | None = None
) -> httpx.Response:
    """Take a mark back, as a page that says which one it shows when ``marked_at`` is given."""
    named = {} if marked_at is None else {"marked_at": marked_at}
    return await client.delete(f"/marks/{posting}", params=named, headers=reader.headers)


async def marks(
    client: httpx.AsyncClient, reader: Reader, kind: str, offset: int = 0
) -> dict[str, Any]:
    response = await client.get(
        "/marks", params={"kind": kind, "offset": offset}, headers=reader.headers
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


# A lead as marks have kept it since the first one, written out by hand. A mark
# is read for good, so this copy must stay readable as it is: when a change of
# ``Lead`` fails here, change ``Lead``, or the stored copies in a migration.
KEPT_LEAD = {
    "posting_id": 7,
    "title": "Harbour Engineer",
    "company": "Ottermere Example",
    "location": None,
    "url": "https://boards.example.com/jobs/7",
    "source": "greenhouse",
    "published_at": None,
    "score": 4,
    "reason": "A fair match.",
    "scored_at": "2026-09-02T12:00:00Z",
    "fit": None,
    "matches": ["Eight years of Go"],
    "gaps": None,
    "pay_ask": None,
    "posted_pay_low": 180000,
    "posted_pay_high": None,
    "workplace": "on-site",
    "rank": 41,
}
