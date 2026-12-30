"""Which postings reach a person, and one job listed on several boards.

Every posting stays as its board gives it; nothing is merged or deleted. Two
postings are the same job when their company, title and place match once
capitals, spaces and punctuation are set aside (``Posting.job_key``), they are
on different boards, and they were open at the same time. Such a posting is
the other's twin. Two that match on one board are two openings, and stay two.

Invariant: a posting counts for a person if the fetcher's settings name its
board, or if the person holds a live link to a posting of that board
(``_counts_for``). So a board that only links brought in reaches the people who
linked it, and changes nothing of anyone else: neither what is rated on their
key, nor how much, nor which copy of a job they see. The rule is asked where open
postings are listed: to be rated, as leads, and among those that the checks
dropped. What reads one posting by its id does not ask it. It goes by what the
person already has on the posting, a rating or a link, so a job that they marked,
starred, or had something written about stays theirs to read.

Invariant: a person pays for one rating of a job that could be read, however
many boards list it, while the board it was rated on counts for them or is one
they linked once. The choice of what to rate begins and ends here:

- ``still_to_be_rated`` gives the open postings that count for this person and
  that they have no answer for, and no twin of which, open or closed since,
  has a rating for them. An answer that could not be read stops only the
  posting it was about. The rating of a twin on a board that does not count
  for them spares nothing: a stranger's copy must not keep the real job from
  being rated. It does if they linked that board once, though the link is gone:
  they paid for it. It does not if the settings have lost the board since and
  only other people link it, as ``settings_boards`` does not tell what it once
  held. The same job on another board is then rated again, and paid for again.
- ``one_board_each`` picks, of those left for one job, the ones on the first
  board, from rows already read. Boards are in a fixed order, by source and
  then by name, with Jobicy's after every other: it lists other employers'
  jobs, so the employer's own posting goes first. A stale posting is set aside
  before that: one last seen more than ``SLACK`` before the newest open posting
  of its job, on a board nobody reads any more. It would hold back a live copy.

What the person's search and checks keep out is left out between the two: a
posting dropped after a board is chosen would hold back its twins for good.
What they asked for by name is taken out between the two as well, before the
search, with its twins (``asked_for_first``): it is rated itself, on the board
they named.

Invariant: each job is one lead. Its posting is the open one that has the
rating, or on the first board when several have; its two openings on that
board are two leads. Once the rated posting closes, or goes stale while a
twin does not, an open twin takes its place and reads the same rating, so the
person keeps the lead and pays nothing more. The rating was then made from the
other posting's words, which can differ from those of the one shown. The posting
that has the rating may be on a board that does not count for them: the lead is
still the open posting of a board that does.

Invariant: a job a person's checks drop on several boards is counted once
wherever the dropped are listed (``shown_among``).

Invariant: a job a person marked, applied for or passed on, is neither in their
leads nor chosen for rating until they take the mark back; a batch that had
already chosen it when they marked it still rates it. The mark reaches every
posting with the company, title and place the marked one has today, on any
board and whenever it opened: wider than a twin, so the same job listed again
months later does not come back as new. The other side of that is a second
opening, the same in all three, which leaves with the first. The person can
always take the mark back.

A mark has a limit. When one board alone rewords a job after it was marked, the
marked posting or a copy of it, the two no longer match, and the copy is a lead,
or left to be rated, again.

Invariant: a star reaches as far as a mark does, so a starred job is starred
whichever board's posting of it is shown, and unstarring it takes away the
star on every board (``stars_of_job``). So does what a model wrote for them on a
job (``writings_of_job``): it is read, replaced and thrown away on any of its boards.
Both have the limit of a mark: a copy that no longer matches is without them.

What this misses, so a job is rated and shown twice: a company under two
names, which is common, since Lever and Ashby give no company name and the
board's stands in for it ("otmr" on one and "Ottermere Analytics" on another);
a title worded another way, from the start or by one board's later edit; a
place written another way, or several places in another order; and a job that
moves along three boards, never open on the first and the last at one time: the
posting between reads the first one's rating, and has none of its own for the
last to read. Jobicy's places are countries and regions, so its "Germany" and an
employer's "Berlin, Germany" do not meet, and many jobs it shares with an
employer's board appear twice.

What it can wrongly merge: two openings of one company with the same title and
place, each on its own board; two openings on a later board, while a twin on an
earlier one holds their rating; two titles that differ only in punctuation or a
space ("Engineer 1/2" and "Engineer 12", "Engineer I/II" and "Engineer III");
and two companies whose names match. The person sees one of the two, and the
other once that one closes.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import (
    ColumnElement,
    ScalarSelect,
    Select,
    Subquery,
    and_,
    case,
    exists,
    func,
    or_,
    select,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased
from sqlalchemy.sql.base import ReadOnlyColumnCollection

from job_board.models import (
    LeadMark,
    LeadStar,
    LeadWriting,
    PastedLink,
    Posting,
    Score,
    SettingsBoard,
)
from job_board.postings.unrated_requests import waits_a_day

# What two boards say within this of each other counts as said at one time: a
# run of the fetcher can be late, or miss a board, without the job changing.
SLACK = timedelta(days=2)

# The one source whose postings are not their employer's own. For a second, make it
# a set, and change both ``_place`` and ``_place_of``. Nothing ties it to
# the fetcher's list of sources (fetcher/internal/sources/sources.go) or to the
# one the pages credit (frontend/src/components/job/SourceCredit.tsx); CLAUDE.md
# names every place a new source is written.
_LISTS_OTHERS_JOBS = "jobicy"

type _Column[T] = ColumnElement[T] | InstrumentedAttribute[T]
# The table of postings, or a subquery's columns, which have the same names.
type _Listed = type[Posting] | ReadOnlyColumnCollection[str, Any]


class Listing(Protocol):
    """A row of ``still_to_be_rated``, whatever else its reader adds to it."""

    @property
    def job_key(self) -> str: ...
    @property
    def source(self) -> str: ...
    @property
    def board(self) -> str: ...
    @property
    def fresh(self) -> bool: ...


def _counts_for(
    person_id: int, posting: type[Posting], *, or_did: bool = False
) -> ColumnElement[bool]:
    """Whether a posting's board is one the settings name, or one the person has a live link to.

    A link to any posting of the board is enough. ``or_did`` counts a link that
    they took back as well.

    Two lookups joined by "or", never one over the union of the two: PostgreSQL
    turns that into a join, and before it has counted a new table it can expect
    so few rows of it that it then goes through every pair of a job's postings.
    """
    linked = select(PastedLink.source, PastedLink.board).where(PastedLink.person_id == person_id)
    if not or_did:
        linked = linked.where(PastedLink.removed_at.is_(None))
    named = select(SettingsBoard.source, SettingsBoard.board)
    board = tuple_(posting.source, posting.board)
    return or_(board.in_(named), board.in_(linked))


def _place(source: _Column[str], board: _Column[str]) -> tuple[ColumnElement[Any], ...]:
    """A board's place in the fixed order.

    By the characters alone, as ``_place_of`` gives it in Python: the
    database's language could pass over a dash or a capital.
    """
    return (source == _LISTS_OTHERS_JOBS, source.collate("C"), board.collate("C"))


def _place_of(row: Listing) -> tuple[bool, str, str]:
    """``_place``, for a row already read. The two must give one order."""
    return (row.source == _LISTS_OTHERS_JOBS, row.source, row.board)


def _fresh(last_seen_at: _Column[datetime], job_key: _Column[str]) -> ColumnElement[bool]:
    """Whether a posting was seen within ``SLACK`` of the newest of its job among the rows."""
    return last_seen_at >= func.max(last_seen_at).over(partition_by=job_key) - SLACK


def _on_the_board_shown(
    rows: ReadOnlyColumnCollection[str, Any], *, first: tuple[ColumnElement[Any], ...] = ()
) -> ColumnElement[bool]:
    """Whether a row is on the board its job is shown from, of the boards among the rows.

    A fresh posting goes before a stale one, then by ``first``, then by the fixed order.
    """

    def shown(value: ColumnElement[str]) -> ColumnElement[str]:
        return func.first_value(value).over(
            partition_by=rows.job_key,
            order_by=(rows.fresh.desc(), *first, *_place(rows.source, rows.board)),
        )

    return and_(rows.source == shown(rows.source), rows.board == shown(rows.board))


def _open_when_first_seen(one: _Listed, other: _Listed) -> ColumnElement[bool]:
    """Whether ``other`` was open when ``one`` was first seen, or closed after."""
    return or_(other.closed_at.is_(None), other.closed_at >= one.first_seen_at - SLACK)


def _twin_of_an_open_one(one: _Listed, other: _Listed) -> ColumnElement[bool]:
    """Whether ``other`` is the twin of ``one``, which is open and has the same ``job_key``.

    That is all ``twins`` asks of an open posting: one still open was open when
    any other was first seen. The key is left to the caller, whose statement
    asks for it on its own so that the index on it can answer.
    """
    return and_(
        or_(other.source != one.source, other.board != one.board),
        _open_when_first_seen(one, other),
    )


def twins(one: type[Posting], other: type[Posting]) -> ColumnElement[bool]:
    """Whether two postings, open or closed, are one job on two boards."""
    return and_(
        other.job_key == one.job_key,
        _twin_of_an_open_one(one, other),
        _open_when_first_seen(other, one),
    )


def rating_read(posting: type[Posting], person_id: int) -> ScalarSelect[int]:
    """The id of the score this person has for a posting, open or closed, or null.

    Its own, or else the twin's on the first board, which is the one
    ``leads_of`` has an open posting read. Never another person's.
    """
    rated = aliased(Posting)
    own = rated.id == posting.id
    return (
        select(Score.id)
        .join(rated, rated.id == Score.posting_id)
        # The key on its own, as in ``leads_of``, so that its index can answer.
        .where(rated.job_key == posting.job_key, or_(own, twins(posting, rated)))
        .where(Score.person_id == person_id, Score.outcome == "scored")
        .order_by(own.desc(), *_place(rated.source, rated.board), rated.id)
        .limit(1)
        .correlate(posting)
        .scalar_subquery()
    )


async def is_rated_for(session: AsyncSession, person_id: int, posting_id: int) -> bool:
    """Whether this person has a rating of a posting, open or closed, or of a twin of it."""
    rated = select(rating_read(Posting, person_id)).where(Posting.id == posting_id)
    return await session.scalar(rated) is not None


def job_key_of(posting_id: int) -> ScalarSelect[str]:
    """The key of a posting's job, for a statement that starts from the posting's number."""
    return select(Posting.job_key).where(Posting.id == posting_id).scalar_subquery()


def marks_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    """The ids of the marks this person has on a job, by its key, correlated to its query."""
    marked = aliased(Posting)
    return (
        select(LeadMark.id)
        .join(marked, marked.id == LeadMark.posting_id)
        .where(LeadMark.person_id == person_id, marked.job_key == job_key)
    )


def mark_to_answer_with(posting_id: int | _Column[int]) -> tuple[ColumnElement[Any], ...]:
    """The order that puts first, of the marks on a posting's job, the one to answer with.

    That is the one on this posting, which is the one its undo takes back, or
    else the first made. ``job_board.marks.saving`` says how a job gets two.
    """
    return ((LeadMark.posting_id == posting_id).desc(), LeadMark.id.asc())


def stars_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    """The postings of a job, by its key, that this person starred, correlated to its query."""
    starred = aliased(Posting)
    return (
        select(LeadStar.posting_id)
        .join(starred, starred.id == LeadStar.posting_id)
        .where(LeadStar.person_id == person_id, starred.job_key == job_key)
    )


def writings_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    """The ids of all this person asked to be written on a job, by its key, correlated likewise."""
    written = aliased(Posting)
    return (
        select(LeadWriting.id)
        .join(written, written.id == LeadWriting.posting_id)
        .where(LeadWriting.person_id == person_id, written.job_key == job_key)
    )


def still_to_be_rated(person_id: int) -> Subquery:
    """The open postings that count for this person and that they have no answer for.

    Nor is there a twin's rating or a mark. A row for each, with ``posting_id``,
    ``job_key``, ``source``, ``board`` and ``fresh``, which is judged against
    every open posting of the job that counts for them, rated or not. Several
    can be twins of one another: ``one_board_each`` picks. One that a batch asked
    about in the last day, for a refusal of it or no answer, waits and has none. Its
    twins do not wait, so the job may be asked about by its copy on another board.
    """
    rated = aliased(Posting)
    # When each board closed the last of its postings of the job that this person
    # has a rating for, or null while one is open. One row for each job and board
    # keeps the search below short however many openings one board repeats.
    rating = (
        select(
            rated.job_key,
            rated.source,
            rated.board,
            case(
                (func.bool_or(rated.closed_at.is_(None)), None),
                else_=func.max(rated.closed_at),
            ).label("closed_at"),
        )
        .join(Score, Score.posting_id == rated.id)
        .where(Score.person_id == person_id, Score.outcome == "scored")
        .where(_counts_for(person_id, rated, or_did=True))
        .group_by(rated.job_key, rated.source, rated.board)
        # Worked out on its own. Dispatch asks only whether any posting is left,
        # and to give a first row soon PostgreSQL 18 would look up a rating for
        # every posting ever stored, one at a time, though it has to have all of
        # these ratings before it can give that row. It has no name, since one
        # statement can ask this of two people.
        .cte()
        .prefix_with("MATERIALIZED")
    )
    listed = (
        select(
            Posting.id.label("posting_id"),
            Posting.job_key,
            Posting.source,
            Posting.board,
            Posting.first_seen_at,
            _fresh(Posting.last_seen_at, Posting.job_key).label("fresh"),
        )
        .where(Posting.closed_at.is_(None), _counts_for(person_id, Posting))
        .subquery()
    )
    open_one = listed.c
    answered = exists().where(Score.person_id == person_id, Score.posting_id == open_one.posting_id)
    twin_rated = exists().where(
        rating.c.job_key == open_one.job_key,
        _twin_of_an_open_one(open_one, rating.c),
    )
    return (
        select(
            open_one.posting_id, open_one.job_key, open_one.source, open_one.board, open_one.fresh
        )
        .where(
            ~answered.correlate(listed),
            ~waits_a_day(person_id, open_one.posting_id).correlate(listed),
            ~twin_rated.correlate(listed),
            ~marks_of_job(person_id, open_one.job_key).correlate(listed).exists(),
        )
        .subquery()
    )


def one_board_each[Row: Listing](left: Iterable[Row]) -> list[Row]:
    """Of the postings left for each job, those to rate it by.

    In the order given. Drop what must not be rated before this, never after.
    """
    fresh = [row for row in left if row.fresh]
    first: dict[str, tuple[bool, str, str]] = {}
    for row in fresh:
        place = _place_of(row)
        first[row.job_key] = min(first.get(row.job_key, place), place)
    return [row for row in fresh if first[row.job_key] == _place_of(row)]


def asked_for_first[Row: Listing](
    asked: Iterable[Row], others: Iterable[Row]
) -> tuple[list[Row], list[Row]]:
    """Of the postings left that a person asked for, those to rate; and the others but their twins.

    One board for each job, as ``one_board_each`` picks it, save that a stale
    posting is rated when they asked for no fresh one: they named it. A second
    opening on the board picked stays among the others. In the orders given.
    """
    asked = list(asked)
    first: dict[str, tuple[bool, tuple[bool, str, str]]] = {}
    for row in asked:
        place = (not row.fresh, _place_of(row))
        first[row.job_key] = min(first.get(row.job_key, place), place)
    board = {job_key: place for job_key, (_, place) in first.items()}

    def on_its_board(row: Row) -> bool:
        here = _place_of(row)
        return board.get(row.job_key, here) == here

    return list(filter(on_its_board, asked)), list(filter(on_its_board, others))


def leads_of(person_id: int) -> Subquery:
    """The person's leads: the id of each open posting to show, and of the score it reads.

    Every score in it is this person's and was read, every posting counts for
    them, and no job in it is one they marked.
    """
    rated = aliased(Posting)
    own = rated.id == Posting.id
    twin = _twin_of_an_open_one(Posting, rated)
    # Each open posting with every rating it can read. The first is the one it
    # does: its own, or else the twin's on the first board.
    readable = (
        select(
            Posting.id.label("posting_id"),
            Posting.job_key,
            Posting.source,
            Posting.board,
            Posting.last_seen_at,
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
        .join(rated, and_(rated.job_key == Posting.job_key, or_(own, twin)))
        .join(Score, Score.posting_id == rated.id)
        .where(Posting.closed_at.is_(None), Score.person_id == person_id, Score.outcome == "scored")
        .where(_counts_for(person_id, Posting))
        .where(~marks_of_job(person_id, Posting.job_key).correlate(Posting).exists())
        .subquery()
    )
    # One row for each posting that could be shown.
    one = readable.c
    candidates = (
        select(readable, _fresh(one.last_seen_at, one.job_key).label("fresh"))
        .where(one.choice == 1)
        .subquery()
    )
    columns = candidates.c
    placed = select(
        columns.posting_id,
        columns.score_id,
        _on_the_board_shown(columns, first=(columns.own.desc(),)).label("shown"),
    ).subquery()
    return select(placed.c.posting_id, placed.c.score_id).where(placed.c.shown).subquery()


def shown_among(postings: Select[int], person_id: int) -> Subquery:
    """Of these open postings, given by id, the ``posting_id`` of each to show the person.

    For a list of postings nobody rated: each job is in it once, from the board
    ``leads_of`` would show it from, and two openings on that board are two. One
    that counts for them no more, on a list kept from an earlier day, is left out.
    """
    given = (
        select(
            Posting.id.label("posting_id"),
            Posting.job_key,
            Posting.source,
            Posting.board,
            _fresh(Posting.last_seen_at, Posting.job_key).label("fresh"),
        )
        .where(Posting.id.in_(postings), _counts_for(person_id, Posting))
        .subquery()
    )
    placed = select(given.c.posting_id, _on_the_board_shown(given.c).label("shown")).subquery()
    return select(placed.c.posting_id).where(placed.c.shown).subquery()
