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
from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import aliased

from job_board.duplicates import twins
from job_board.links.addresses import Source
from job_board.links.postings import NAMED_BY_LINK
from job_board.models import FetchRun, PastedLink, Posting, Score

LinkState = Literal["waiting", "open", "closed", "not_listed", "unreadable"]
# "scored" when the posting has a rating, or reads the one its twin on another board
# has. "unreadable" when the answer about this posting could not be used: it is never
# asked about again, though a twin still can be.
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
    copy, copys_score = aliased(Posting), aliased(Score)
    twin_scored = (
        select(copys_score.id)
        .join(copy, copy.id == copys_score.posting_id)
        .where(
            twins(Posting, copy),
            copys_score.person_id == PastedLink.person_id,
            copys_score.outcome == "scored",
        )
        .correlate(Posting, PastedLink)
        .exists()
    )
    scoring = case(
        (or_(Score.outcome == "scored", twin_scored), "scored"),
        else_=func.coalesce(Score.outcome, "not_yet"),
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
            Posting.company,
            Posting.location,
            Posting.url,
            scoring.label("scoring"),
        )
        .outerjoin(Posting, NAMED_BY_LINK)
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
