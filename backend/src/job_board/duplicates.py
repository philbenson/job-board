"""One job listed on several boards: rated once for each person, and shown once.

Every posting stays as its board gives it; nothing is merged or deleted. Two
postings are the same job when their company, title and place match once
capitals, spaces and punctuation are set aside (``Posting.job_key``), they are
on different boards, and they were open at the same time. Such a posting is
the other's twin. Two that match on one board are two openings, and stay two.

Invariant: a person pays for one rating of a job, however many boards list it.
A posting is not rated while a twin of it, open or closed since, has been
rated for them; and of twins nobody has rated, the one on the first board is.
Boards are in a fixed order, by source and then by name, with Jobicy's after
every other: it lists other employers' jobs, so the employer's own posting is
the one rated and shown when both are known.

Invariant: each job is one lead. Its posting is the open one that has the
rating, or on the first board when several have; its two openings on that
board are two leads. Once the rated posting closes, an open twin takes its
place and reads the same rating, so the person keeps the lead and pays
nothing more. The rating was then made from the closed posting's words, which
can differ from those of the one shown.

What this misses, so a job is rated and shown twice: a company under two
names, which is common, since Lever and Ashby give no company name and the
board's stands in for it ("otmr" on one and "Ottermere Analytics" on another);
a title worded another way; and a place written another way, or several places
in another order. Jobicy's places are countries and regions, so its "Germany"
and an employer's "Berlin, Germany" do not meet, and many jobs it shares with
an employer's board appear twice.

What it can wrongly merge: two openings of one company with the same title and
place, each on its own board, and two companies whose names match. The person
sees one of the two, and the other once that one closes.
"""

from typing import Any

from sqlalchemy import ColumnElement, Subquery, and_, exists, func, or_, select, tuple_
from sqlalchemy.orm import InstrumentedAttribute, aliased

from job_board.models import Posting, Score

_LISTS_OTHERS_JOBS = "jobicy"  # the one source whose postings are not their employer's own


_Text = ColumnElement[str] | InstrumentedAttribute[str]


def _place(source: _Text, board: _Text) -> tuple[_Text | ColumnElement[bool], ...]:
    """Where a board comes in the fixed order, for an "order by" or a comparison."""
    return (source == _LISTS_OTHERS_JOBS, source, board)


def _twins(one: type[Posting], other: type[Posting]) -> ColumnElement[bool]:
    """Whether ``other`` is a twin of ``one``, which is open."""
    return and_(
        other.job_key == one.job_key,
        or_(other.source != one.source, other.board != one.board),
        or_(other.closed_at.is_(None), other.closed_at > one.first_seen_at),
    )


def _rated(person_id: int, posting: type[Posting]) -> ColumnElement[bool]:
    """Whether this person has been rated against the open posting or a twin of it.

    An answer that could not be read counts: it was paid for.
    """
    listed = aliased(Posting)
    return or_(
        exists()
        .where(Score.person_id == person_id, Score.posting_id == posting.id)
        .correlate(posting),
        exists()
        .where(Score.person_id == person_id, Score.posting_id == listed.id, _twins(posting, listed))
        .correlate(posting),
    )


def to_be_rated(person_id: int) -> ColumnElement[bool]:
    """Whether an open ``Posting`` is the one to rate its job by, for this person.

    It waits for a twin on an earlier board only while that twin is itself
    still to be rated. A twin another opening's rating already covers never
    will be, and waiting for it would lose this opening for good.
    """
    earlier = aliased(Posting)
    waits = (
        exists()
        .where(
            _twins(Posting, earlier),
            earlier.closed_at.is_(None),
            tuple_(*_place(earlier.source, earlier.board))
            < tuple_(*_place(Posting.source, Posting.board)),
            ~_rated(person_id, earlier),
        )
        .correlate(Posting)
    )
    return and_(~_rated(person_id, Posting), ~waits)


def leads_of(person_id: int) -> Subquery:
    """The person's leads: the id of each open posting to show, and of the score it reads.

    Every score in it is this person's and was read.
    """
    rated = aliased(Posting)
    own = rated.id == Posting.id
    # Each open posting with every rating it can read. The first is the one it
    # does: its own, or else the twin's on the first board.
    readable = (
        select(
            Posting.id.label("posting_id"),
            Posting.job_key,
            Posting.source,
            Posting.board,
            Score.id.label("score_id"),
            own.label("own"),
            func.row_number()
            .over(
                partition_by=Posting.id,
                order_by=(own.desc(), *_place(rated.source, rated.board), rated.id),
            )
            .label("choice"),
        )
        # The key is asked for on its own so that the index on it can answer:
        # inside the "or" it could not.
        .join(rated, and_(rated.job_key == Posting.job_key, or_(own, _twins(Posting, rated))))
        .join(Score, Score.posting_id == rated.id)
        .where(Posting.closed_at.is_(None), Score.person_id == person_id, Score.outcome == "scored")
        .subquery()
    )
    columns = readable.c

    def shown(value: ColumnElement[Any]) -> ColumnElement[Any]:
        """The value on the board the job is shown from."""
        return func.first_value(value).over(
            partition_by=columns.job_key,
            order_by=(columns.own.desc(), *_place(columns.source, columns.board)),
        )

    placed = (
        select(
            columns.posting_id,
            columns.score_id,
            and_(
                columns.source == shown(columns.source), columns.board == shown(columns.board)
            ).label("shown"),
        )
        .where(columns.choice == 1)
        .subquery()
    )
    return select(placed.c.posting_id, placed.c.score_id).where(placed.c.shown).subquery()
