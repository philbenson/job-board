"""Which postings reach a person, and one job listed on several boards.

Nothing is merged or deleted. Two postings are the same job, and each is the
other's twin, when their company, title and place match once capitals, spaces and
punctuation are set aside (``Posting.job_key``), they are on different boards, and
they were open at the same time. Two that match on one board are two openings.

These rules hold:

- A posting counts for a person if the fetcher's settings name its board, if
  they hold a live link to a posting of that board, or if they added it
  (``counts_for``). So a board that only links brought in, or a job that one person
  added, changes nothing for anyone else: neither what is rated on their key nor
  which copy of a job they see. The rule is asked wherever open postings are listed.
  What reads one posting by its id goes by what the person has on it instead, so a
  job that they marked, starred or had something written about stays theirs to read.
- A posting that a person added (``Posting.person_id``) gives way to a board's of the
  same job (``_lists_the_job_of``), and then the board's is theirs to act on. To
  everybody else its id is one that does not exist. What a request or a model names by
  its id is looked up through ``theirs_to_act_on`` or ``job_key_of``, which both ask
  whose it is.
- A person pays for one rating of a job, however many boards list it
  (``still_to_be_rated``, then ``one_board_each``).
- A job is one lead (``leads_of``), and is listed once among those that the checks
  dropped (``shown_among``) and among those that have closed (``closed_leads_of``).
- A mark covers every posting with the job's key, and a star, a writing, a note and a
  document reach as far (``marks_of_job``).

A job is rated and shown twice when its boards write its company, title or place
in different words. It is too when it moves along three boards and is never open on
the first and the last at one time: the posting between them reads the first one's
rating, and has none of its own for the last to read.

Two openings on different boards are wrongly taken for one job when all three match,
even when their titles differ in a space or punctuation that means something
("Engineer 1/2" and "Engineer 12"). The person sees one, and the other once it closes.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import (
    CTE,
    ColumnElement,
    ScalarSelect,
    Select,
    Subquery,
    and_,
    case,
    exists,
    func,
    null,
    or_,
    select,
    true,
    tuple_,
    union_all,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased
from sqlalchemy.sql.base import ReadOnlyColumnCollection

from job_board.models import (
    JobDocument,
    JobNotes,
    LeadMark,
    LeadStar,
    LeadWriting,
    PastedLink,
    Posting,
    Score,
    SettingsBoard,
)
from job_board.postings.unrated_requests import waits_a_day
from job_board.table_codes import MarkKind

# Two boards' dates this close count as one time: a run of the fetcher can be late, or
# miss a board, without the job changing.
SLACK = timedelta(days=2)

# The one source that lists other employers' jobs, so the employer's own posting goes
# before it. For a second, make it a set, and change both ``_place`` and ``_place_of``.
# Nothing ties it to the fetcher's list of sources, or to the one the pages credit
# (SourceCredit.tsx); CLAUDE.md names every place a new source is written.
_LISTS_OTHERS_JOBS = "jobicy"

# Postings with no date of publishing come last. The order is total, so that neither a
# batch nor the posting shown depends on chance.
NEWEST_FIRST = (
    Posting.first_published_at.desc().nulls_last(),
    Posting.first_seen_at.desc(),
    Posting.id.desc(),
)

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


def counts_for(
    person_id: int, posting: type[Posting], *, or_did: bool = False
) -> ColumnElement[bool]:
    """Whether the settings name a posting's board, or the person links to it or added the posting.

    It asks nothing else. A posting that counts may be closed, unrated or of a job that they
    marked, and one that they added may give way to a board's (``_giving_way``). One that
    does not count may still be theirs to act on (``theirs_to_act_on``).

    ``or_did`` counts a link that they took back as well.

    Two lookups joined by "or", never one over the union of the two: PostgreSQL
    turns that into a join, and with no count yet of a new table it can expect so
    few rows that it goes through every pair of a job's postings.
    """
    linked = select(PastedLink.source, PastedLink.board).where(PastedLink.person_id == person_id)
    if not or_did:
        linked = linked.where(PastedLink.removed_at.is_(None))
    named = select(SettingsBoard.source, SettingsBoard.board)
    board = tuple_(posting.source, posting.board)
    return or_(board.in_(named), board.in_(linked), posting.person_id == person_id)


def _lists_the_job_of(
    listed: type[Posting], added: type[Posting], person_id: int
) -> ColumnElement[bool]:
    """Whether ``listed`` is a board's posting of the job that the person ``added``.

    It counts for them, and was open at some time since the day the other was found, in UTC:
    one that closed before that day was another opening.
    """
    the_day = func.date_trunc("day", added.first_seen_at, "UTC")
    return and_(
        listed.job_key == added.job_key,
        listed.person_id.is_(None),
        counts_for(person_id, listed),
        or_(listed.closed_at.is_(None), listed.closed_at >= the_day),
    )


def _giving_way(person_id: int, *, for_rating: bool = False) -> Select[int]:
    """The ids of the postings that the person added and a board lists the job of.

    With ``for_rating``, one whose job no board's posting can be rated for is not among them, and
    is rated instead: of each board's posting still open the answer could not be read, or it waits
    a day to be asked about again. It then reads the rating of the added one. When no board's is
    still open the added one gives way all the same, since nothing would show its rating.

    Leave these out before the copies of a job are compared (``_fresh``). Nothing fetches an
    added posting again, so the time it was last seen stays at the day it was added. ``_fresh``
    would then take it for a copy on a board that is no longer read. Added after the board's
    copy, it would be the newer of the two, and ``_fresh`` would take the board's for that
    instead.

    They are asked for once, never by a lookup for each posting. PostgreSQL counts the cost of
    such a lookup for every open posting, though only an added one needs it, and picks its plan
    by that. With no count yet of a new table, a list of 9,000 leads then took four seconds,
    and not a tenth of one.
    """
    added, listed = aliased(Posting), aliased(Posting)
    giving_way = (
        select(added.id)
        .join(listed, _lists_the_job_of(listed, added, person_id))
        .where(added.person_id == person_id)
    )
    if not for_rating:
        return giving_way
    unreadable = exists().where(
        Score.person_id == person_id, Score.posting_id == listed.id, Score.outcome != "scored"
    )
    held_back = or_(
        unreadable.correlate(listed), waits_a_day(person_id, listed.id).correlate(listed)
    )
    one_is_not = func.bool_or(~held_back).filter(listed.closed_at.is_(None))
    return giving_way.group_by(added.id).having(func.coalesce(one_is_not, true()))


# A posting that a person added and has not given the text of. A board's posting with no text is
# another case: the board has none to give, and the rest of it is rated and asked about.
_WAITS_FOR_ITS_TEXT = and_(Posting.person_id.is_not(None), Posting.content_html.is_(None))


def _place(source: _Column[str], board: _Column[str]) -> tuple[ColumnElement[Any], ...]:
    """A board's place in the fixed order, the same that ``_place_of`` gives a row in Python.

    So it goes by the characters alone: the database's language could pass over a
    dash or a capital.
    """
    return (source == _LISTS_OTHERS_JOBS, source.collate("C"), board.collate("C"))


def _place_of(row: Listing) -> tuple[bool, str, str]:
    return (row.source == _LISTS_OTHERS_JOBS, row.source, row.board)


def _fresh(last_seen_at: _Column[datetime], job_key: _Column[str]) -> ColumnElement[bool]:
    """Whether a posting was seen within ``SLACK`` of the newest of its job among the rows."""
    return last_seen_at >= func.max(last_seen_at).over(partition_by=job_key) - SLACK


def _on_the_board_shown(
    rows: ReadOnlyColumnCollection[str, Any], *, first: tuple[ColumnElement[Any], ...] = ()
) -> ColumnElement[bool]:
    """Whether a row is on the board its job is shown from, of the boards among the rows."""

    def shown(value: ColumnElement[str]) -> ColumnElement[str]:
        return func.first_value(value).over(
            partition_by=rows.job_key,
            order_by=(rows.fresh.desc(), *first, *_place(rows.source, rows.board)),
        )

    return and_(rows.source == shown(rows.source), rows.board == shown(rows.board))


def _open_when_first_seen(one: _Listed, other: _Listed) -> ColumnElement[bool]:
    """Whether ``other`` was open when ``one`` was first seen, or closed after."""
    return or_(other.closed_at.is_(None), other.closed_at >= one.first_seen_at - SLACK)


def _twin_of_open(one: _Listed, other: _Listed) -> ColumnElement[bool]:
    """Whether ``other`` is the twin of ``one``, which is open and has the same ``job_key``.

    ``twins`` also asks whether ``one`` was open when ``other`` was first seen, which holds of
    any that still is. The caller asks for the key on its own, since inside an "or" the index
    on it could not answer.
    """
    return and_(
        or_(other.source != one.source, other.board != one.board),
        _open_when_first_seen(one, other),
    )


def twins(one: type[Posting], other: type[Posting]) -> ColumnElement[bool]:
    """Whether two postings, open or closed, are one job on two boards."""
    return and_(
        other.job_key == one.job_key,
        _twin_of_open(one, other),
        _open_when_first_seen(other, one),
    )


def _reads_its_twin(
    posting: type[Posting], rated: type[Posting], person_id: int
) -> ColumnElement[bool]:
    """Whether a posting, open or closed, can read this person's rating of its twin ``rated``.

    The rating of a posting that they added is read by a board's posting of that job alone. They
    chose its words, and could otherwise act on any posting that has the same ones, such as one
    on a board that only somebody else linked.
    """
    readable = or_(rated.person_id.is_(None), _lists_the_job_of(posting, rated, person_id))
    return and_(twins(posting, rated), readable)


def _first_to_read(posting: type[Posting], rated: type[Posting]) -> tuple[ColumnElement[Any], ...]:
    """The order that puts first, of the ratings a posting can read, the one that it does.

    That is its own, or else the one from the first board.
    """
    own = rated.id == posting.id
    return (own.desc(), *_place(rated.source, rated.board), rated.id.asc())


def rating_read(posting: type[Posting], person_id: int) -> ScalarSelect[int]:
    """The id of the score this person has for a posting, open or closed, or null.

    It is the posting's own, or else the twin's that ``leads_of`` would read. Of another
    person's own posting it can be a twin's too, and nothing here asks whose it is: that
    is for ``theirs_to_act_on``.
    """
    rated = aliased(Posting)
    return (
        select(Score.id)
        .join(rated, rated.id == Score.posting_id)
        .where(rated.job_key == posting.job_key)
        .where(or_(rated.id == posting.id, _reads_its_twin(posting, rated, person_id)))
        .where(Score.person_id == person_id, Score.outcome == "scored")
        .order_by(*_first_to_read(posting, rated))
        .limit(1)
        .correlate(posting)
        .scalar_subquery()
    )


def _anybodys_or_theirs(person_id: int) -> ColumnElement[bool]:
    return or_(Posting.person_id.is_(None), Posting.person_id == person_id)


def _of_a_job_they_added(person_id: int) -> ColumnElement[bool]:
    """Whether the person added the posting, or it is a board's of a job that they added."""
    added = aliased(Posting)
    listed = exists().where(
        added.person_id == person_id, _lists_the_job_of(Posting, added, person_id)
    )
    return or_(Posting.person_id == person_id, listed.correlate(Posting))


def gives_way(person_id: int) -> ColumnElement[bool]:
    """Whether a posting is one that the person added and that gives way to a board's.

    It is an expression over ``postings``.
    """
    return Posting.id.in_(_giving_way(person_id))


def theirs_to_act_on(person_id: int) -> ColumnElement[bool]:
    """Whether a posting, open or closed, is one the person can do something about.

    It is an expression over ``postings``. The posting is anybody's or their own, and is one
    that they added, one of a job that they added, or one whose job is rated for them.
    """
    return and_(
        _anybodys_or_theirs(person_id),
        or_(_of_a_job_they_added(person_id), rating_read(Posting, person_id).is_not(None)),
    )


async def is_theirs_to_act_on(session: AsyncSession, person_id: int, posting_id: int) -> bool:
    found = select(Posting.id).where(Posting.id == posting_id, theirs_to_act_on(person_id))
    return await session.scalar(found) is not None


async def awaits_its_text(session: AsyncSession, posting_id: int) -> bool:
    """Whether a person added the posting and has not given its text yet."""
    waits = select(Posting.id).where(Posting.id == posting_id, _WAITS_FOR_ITS_TEXT)
    return await session.scalar(waits) is not None


def job_key_of(person_id: int, posting_id: int) -> ScalarSelect[str]:
    """The key of a posting's job, or null for one that does not exist or is another person's.

    With a null key there is no mark, star, writing, note or document of the job to find.
    """
    return (
        select(Posting.job_key)
        .where(Posting.id == posting_id, _anybodys_or_theirs(person_id))
        .scalar_subquery()
    )


def marks_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    """The ids of the marks this person has on a job.

    They go by the key alone, which is wider than a twin. So the same job listed again
    months later does not come back as new, and a second opening that reads the same
    leaves with the first. A posting reworded since the mark no longer matches, and a
    request to rate the job that was already sent still gives its rating.
    """
    marked = aliased(Posting)
    return (
        select(LeadMark.id)
        .join(marked, marked.id == LeadMark.posting_id)
        .where(LeadMark.person_id == person_id, marked.job_key == job_key)
    )


def mark_to_answer_with(posting_id: int | _Column[int]) -> tuple[ColumnElement[Any], ...]:
    """The order that puts first, of the marks on a posting's job, the one to answer with.

    That is this posting's own, which its undo takes back, or else the first made.
    """
    return ((LeadMark.posting_id == posting_id).desc(), LeadMark.id.asc())


def kind_of_mark(person_id: int) -> ScalarSelect[MarkKind]:
    """What the person did about the job of a posting, or null. It is an expression over
    ``postings``.
    """
    return (
        select(LeadMark.kind)
        .where(LeadMark.id.in_(marks_of_job(person_id, Posting.job_key).correlate(Posting)))
        .order_by(*mark_to_answer_with(Posting.id))
        .limit(1)
        .correlate(Posting)
        .scalar_subquery()
    )


def stars_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    """The ids of the postings of a job that this person starred."""
    starred = aliased(Posting)
    return (
        select(LeadStar.posting_id)
        .join(starred, starred.id == LeadStar.posting_id)
        .where(LeadStar.person_id == person_id, starred.job_key == job_key)
    )


def writings_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    written = aliased(Posting)
    return (
        select(LeadWriting.id)
        .join(written, written.id == LeadWriting.posting_id)
        .where(LeadWriting.person_id == person_id, written.job_key == job_key)
    )


def notes_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    noted = aliased(Posting)
    return (
        select(JobNotes.id)
        .join(noted, noted.id == JobNotes.posting_id)
        .where(JobNotes.person_id == person_id, noted.job_key == job_key)
    )


def note_to_answer_with(posting_id: int | _Column[int]) -> tuple[ColumnElement[Any], ...]:
    """The order of ``mark_to_answer_with``, for notes."""
    return ((JobNotes.posting_id == posting_id).desc(), JobNotes.id.asc())


def notes_by_posting(person_id: int) -> Subquery:
    """The ``note_id`` of the note that answers for each posting that the person's notes cover.

    A list joins it once. A lookup for each lead goes through all their notes every time while
    PostgreSQL has no count of the table yet.
    """
    noted, covered = aliased(Posting), aliased(Posting)
    return (
        select(covered.id.label("posting_id"), JobNotes.id.label("note_id"))
        .join(noted, noted.id == JobNotes.posting_id)
        .join(covered, covered.job_key == noted.job_key)
        .where(JobNotes.person_id == person_id)
        .ext(distinct_on(covered.id))
        .order_by(covered.id, *note_to_answer_with(covered.id))
        .subquery()
    )


def documents_of_job(person_id: int, job_key: _Column[str]) -> Select[int]:
    """The ids of the documents that this person keeps beside a job."""
    kept = aliased(Posting)
    return (
        select(JobDocument.id)
        .join(kept, kept.id == JobDocument.posting_id)
        .where(JobDocument.person_id == person_id, kept.job_key == job_key)
    )


def keeps_documents(person_id: int) -> ColumnElement[bool]:
    """Whether this person keeps any beside a posting's job, in a statement over ``postings``."""
    return documents_of_job(person_id, Posting.job_key).correlate(Posting).exists()


def still_to_be_rated(person_id: int) -> Subquery:
    """The open postings that are left to rate for this person.

    Each counts for them, and has neither an answer for them nor a mark. One that they
    added has a text to rate, and no board's posting to be rated instead (``_giving_way``).
    No twin of it, open or closed since, has a rating for them, so long as the twin's board
    counts for them or is one they linked once. So a job rated on a board that the
    settings have lost is paid for again on another, once somebody else has linked the
    lost one: its row in ``settings_boards`` goes then, and nothing says that it was there.
    An answer that could not be read, or one that a batch waits a day to ask for again,
    holds back that posting alone and not its twins.

    ``fresh`` is judged against every open posting of the job that counts for them,
    rated or not. Several rows can be twins of one another: ``one_board_each`` picks.
    """
    rated = aliased(Posting)
    # When each board closed the last posting of the job that this person has a rating
    # for, or null while one is open. One row for each job and board keeps the search
    # below short however many openings one board repeats.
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
        .where(counts_for(person_id, rated, or_did=True))
        .group_by(rated.job_key, rated.source, rated.board)
        # Worked out on its own. Dispatch asks only whether any posting is left, and to
        # give a first row soon PostgreSQL 18 would look up a rating for every posting
        # ever stored, one at a time, though it has to have all of these ratings before
        # it can give that row. It has no name, since one statement can ask this of two
        # people.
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
        .where(Posting.closed_at.is_(None), counts_for(person_id, Posting))
        .where(Posting.id.not_in(_giving_way(person_id, for_rating=True)))
        .where(~_WAITS_FOR_ITS_TEXT)
        .subquery()
    )
    open_one = listed.c
    answered = exists().where(Score.person_id == person_id, Score.posting_id == open_one.posting_id)
    twin_rated = exists().where(
        rating.c.job_key == open_one.job_key,
        _twin_of_open(open_one, rating.c),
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


def first_of_each_job[Row: Listing](rows: Iterable[Row]) -> dict[str, Row]:
    """By its job's key, the first posting in the order given of those on the job's first board.

    A posting that is not fresh is here only when no posting of its job is.
    """
    first: dict[str, Row] = {}
    for row in rows:
        best = first.setdefault(row.job_key, row)
        if (not row.fresh, _place_of(row)) < (not best.fresh, _place_of(best)):
            first[row.job_key] = row
    return first


def one_board_each[Row: Listing](left: Iterable[Row]) -> list[Row]:
    """Of the postings left for each job, those on its first board, in the order given.

    Drop what must not be rated before this, never after: a posting dropped once its
    board is chosen would hold back its twins for good. One that is not fresh would hold back
    a live copy too, since its board is one that nobody reads any more.
    """
    fresh = [row for row in left if row.fresh]
    first = first_of_each_job(fresh)
    return [row for row in fresh if _place_of(first[row.job_key]) == _place_of(row)]


def asked_for_first[Row: Listing](
    asked: Iterable[Row], others: Iterable[Row]
) -> tuple[list[Row], list[Row]]:
    """The postings a person asked for that are to be rated, then the others but for their twins.

    One board for each job, as ``one_board_each`` picks it, save that a stale posting is
    rated when they asked for no fresh one: they named it. A second opening on the board
    picked stays among the others.
    """
    asked = list(asked)
    board = {job_key: _place_of(row) for job_key, row in first_of_each_job(asked).items()}

    def on_its_board(row: Row) -> bool:
        here = _place_of(row)
        return board.get(row.job_key, here) == here

    return list(filter(on_its_board, asked)), list(filter(on_its_board, others))


def leads_of(person_id: int) -> Subquery:
    """The person's leads: the id of each open posting to show, and of the score it reads.

    They are the jobs rated for the person and, with a null ``score_id``, those that they
    added and that nobody has rated.
    """
    rated = _rated_leads(person_id)
    not_rated = _added_and_not_rated(person_id, rated)
    return union_all(
        select(rated.c.posting_id, rated.c.score_id),
        select(not_rated.c.posting_id, null()),
    ).subquery()


def _added_and_not_rated(person_id: int, rated: CTE) -> Subquery:
    """The ``posting_id`` of the one open posting to show of each job that the person added and
    that no lead of ``rated`` is of.

    It is the posting that the app would rate for having been asked: the newest on the first
    board. The job's other openings are no leads of their own until they are rated, since the
    person added one job.
    """
    added = aliased(Posting)
    left = select(Posting.id).where(
        Posting.closed_at.is_(None),
        Posting.job_key.in_(select(added.job_key).where(added.person_id == person_id)),
        Posting.job_key.not_in(select(rated.c.job_key)),
        Posting.id.not_in(_giving_way(person_id)),
        ~marks_of_job(person_id, Posting.job_key).correlate(Posting).exists(),
    )
    shown = shown_among(left, person_id)
    return (
        select(shown.c.posting_id)
        .join(Posting, Posting.id == shown.c.posting_id)
        .ext(distinct_on(Posting.job_key))
        .order_by(Posting.job_key, *NEWEST_FIRST)
        .subquery()
    )


def _rated_leads(person_id: int) -> CTE:
    """The leads that have a rating to read, each with its ``job_key``.

    A job is one lead, though its two openings on one board are two. The posting shown
    is the open one that has the rating, or the one on the first board when several do.
    Once that posting closes, or goes stale while a twin does not, an open twin takes its
    place and reads the same rating, which was made from the other's words. The posting
    shown counts for the person; the one that has the rating may be on a board that does not.
    One that they added is shown while there is no board's to give way to, which then reads
    its rating.
    """
    rated = aliased(Posting)
    own = rated.id == Posting.id
    twin = _twin_of_open(Posting, rated)
    # Each open posting with every rating it can read, the one it does read first.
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
            .over(partition_by=Posting.id, order_by=_first_to_read(Posting, rated))
            .label("choice"),
        )
        .join(rated, and_(rated.job_key == Posting.job_key, or_(own, twin)))
        .join(Score, Score.posting_id == rated.id)
        .where(Posting.closed_at.is_(None), Score.person_id == person_id, Score.outcome == "scored")
        .where(counts_for(person_id, Posting), Posting.id.not_in(_giving_way(person_id)))
        .where(~marks_of_job(person_id, Posting.job_key).correlate(Posting).exists())
        .subquery()
    )
    one = readable.c
    candidates = (
        select(readable, _fresh(one.last_seen_at, one.job_key).label("fresh"))
        .where(one.choice == 1)
        .subquery()
    )
    columns = candidates.c
    placed = select(
        columns.posting_id,
        columns.job_key,
        columns.score_id,
        _on_the_board_shown(columns, first=(columns.own.desc(),)).label("shown"),
    ).subquery()
    leads = select(placed.c.posting_id, placed.c.job_key, placed.c.score_id)
    return leads.where(placed.c.shown).cte()


def closed_leads_of(person_id: int) -> Subquery:
    """The jobs that have closed for the person, in the columns of ``leads_of``.

    A job has closed when no posting of it that counts for them is open, rated or not. A posting of
    their own that is still open, and that gives way to a board's (``_giving_way``), does not keep
    the job open. Without this, a job that its board has closed would be in neither list.

    Each is shown by the posting that closed last, of those that have a rating to read and those
    of a job that the person added. One rated for them is here even when its board counts for them
    no more, since it stays theirs to act on.
    """
    rated, added, listed = aliased(Posting), aliased(Posting), aliased(Posting)
    reads = or_(
        rated.id == Posting.id,
        and_(counts_for(person_id, Posting), _reads_its_twin(Posting, rated, person_id)),
    )
    with_a_rating = (
        select(Posting.id.label("posting_id"), Score.id.label("score_id"))
        .join(rated, rated.job_key == Posting.job_key)
        .join(Score, Score.posting_id == rated.id)
        .where(Posting.closed_at.is_not(None), reads)
        .where(Score.person_id == person_id, Score.outcome == "scored")
        .ext(distinct_on(Posting.id))
        .order_by(Posting.id, *_first_to_read(Posting, rated))
    )
    of_one_added = select(Posting.id, null()).where(
        Posting.closed_at.is_not(None),
        Posting.job_key.in_(select(added.job_key).where(added.person_id == person_id)),
        _of_a_job_they_added(person_id),
    )
    closed = union_all(with_a_rating.subquery().select(), of_one_added).subquery().c
    giving_way = _giving_way(person_id)
    still_open = exists().where(
        listed.job_key == Posting.job_key,
        listed.closed_at.is_(None),
        counts_for(person_id, listed),
        listed.id.not_in(giving_way),
    )
    return (
        select(closed.posting_id, closed.score_id)
        .join(Posting, Posting.id == closed.posting_id)
        .where(Posting.id.not_in(giving_way), ~still_open.correlate(Posting))
        .where(~marks_of_job(person_id, Posting.job_key).correlate(Posting).exists())
        .ext(distinct_on(Posting.job_key))
        .order_by(
            Posting.job_key,
            Posting.closed_at.desc(),
            *_place(Posting.source, Posting.board),
            Posting.id,
            closed.score_id.nulls_last(),
        )
        .subquery()
    )


def shown_among(postings: Select[int], person_id: int) -> Subquery:
    """Of these open postings, given by id, the ``posting_id`` of each to show the person.

    For postings nobody rated: each job is shown from the board that ``leads_of`` would
    show it from. One that counts for the person no more, on a list kept from an earlier
    day, is left out.
    """
    given = (
        select(
            Posting.id.label("posting_id"),
            Posting.job_key,
            Posting.source,
            Posting.board,
            _fresh(Posting.last_seen_at, Posting.job_key).label("fresh"),
        )
        .where(Posting.id.in_(postings), counts_for(person_id, Posting))
        .subquery()
    )
    placed = select(given.c.posting_id, _on_the_board_shown(given.c).label("shown")).subquery()
    return select(placed.c.posting_id).where(placed.c.shown).subquery()
