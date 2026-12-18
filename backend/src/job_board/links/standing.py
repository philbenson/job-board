"""How each of a person's links stands, worked out from the tables when it is read.

Nothing of a link's state is stored. It comes from the posting the link names
and the attempts at its board since it was pasted, so it can never fall behind
them:

- ``open``: the posting is listed on its board, with its details.
- ``closed``: a reading since the paste no longer lists it, with its details.
- ``not_listed``: a reading since the paste, and the board never had it.
- ``unreadable``: every attempt at the board since the paste has failed.
- ``waiting``: the board has not been tried since the paste.

Only readings since the paste count against a link. A posting closed earlier
may well be back: the postings of a board that only links named are closed when
its last link goes, whatever the board still lists.

Invariant: a person sees only their own links, and only their own score's
standing. Nothing here tells whether anyone else pasted the same posting.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import Select, Text, and_, case, cast, func, select

from job_board.links.addresses import Source
from job_board.models import FetchRun, PastedLink, Posting, Score

LinkState = Literal["waiting", "open", "closed", "not_listed", "unreadable"]
# "unreadable" when a rating came back that could not be used, which is never asked for again.
Scoring = Literal["not_yet", "scored", "unreadable"]


class LinkedPosting(BaseModel):
    """What the board says of the posting, and whether it is scored for the person."""

    title: str
    company: str  # the posting's company, or its board's name when the source names none
    location: str | None
    url: str  # the address the board gives, never the one pasted
    scoring: Scoring


class Link(BaseModel):
    """One link: the posting it names, when it was pasted, and how it stands."""

    id: int
    source: Source
    board: str
    external_id: str
    pasted_at: datetime
    state: LinkState
    posting: LinkedPosting | None  # set when the state is open or closed


def links_statement(person_id: int) -> Select[*tuple[Any, ...]]:
    """The person's live links, newest first, each row with its state and posting."""
    tried_since = (
        select(FetchRun.id)
        .where(
            FetchRun.source == PastedLink.source,
            FetchRun.board == PastedLink.board,
            FetchRun.started_at >= PastedLink.pasted_at,
        )
        .correlate(PastedLink)
    )
    read_since = tried_since.where(FetchRun.outcome != "failed")
    state = case(
        (and_(Posting.id.is_not(None), Posting.closed_at.is_(None)), "open"),
        (and_(read_since.exists(), Posting.id.is_not(None)), "closed"),
        (read_since.exists(), "not_listed"),
        (tried_since.exists(), "unreadable"),
        else_="waiting",
    )
    return (
        select(
            PastedLink.id,
            PastedLink.source,
            PastedLink.board,
            PastedLink.external_id,
            PastedLink.pasted_at,
            state.label("state"),
            Posting.title,
            func.coalesce(Posting.company_name, Posting.board).label("company"),
            Posting.location,
            Posting.url,
            func.coalesce(Score.outcome, "not_yet").label("scoring"),
        )
        .outerjoin(
            Posting,
            and_(
                Posting.source == PastedLink.source,
                Posting.board == PastedLink.board,
                cast(Posting.external_id, Text) == PastedLink.external_id,
            ),
        )
        .outerjoin(
            Score,
            and_(Score.posting_id == Posting.id, Score.person_id == PastedLink.person_id),
        )
        .where(PastedLink.person_id == person_id, PastedLink.removed_at.is_(None))
        .order_by(PastedLink.pasted_at.desc(), PastedLink.id.desc())
    )


def link_from(row: Any) -> Link:
    """The link one row of ``links_statement`` describes."""
    details = None
    if row.state in ("open", "closed"):
        details = LinkedPosting.model_validate(row, from_attributes=True)
    return Link(
        id=row.id,
        source=row.source,
        board=row.board,
        external_id=row.external_id,
        pasted_at=row.pasted_at,
        state=row.state,
        posting=details,
    )
