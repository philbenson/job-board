"""Which postings a batch rates: the person's pasted ones, then the newest that fit.

One fits when it is inside their search and their checks keep it.

A posting outside their search, by its title or its place, is counted and not
recorded: that is most of every board.

Invariant: called under the person's scoring lock, in one transaction, so two
selections never write one person's drops at once.

Invariant: a posting the person pasted the link of is put to neither the search
nor the checks, so nothing about its title or place keeps it out, and it is in
no count of what is outside. It must still be left to rate, and it takes a
place in the batch like any other. Its twins on other boards are out of this
batch, with no row and no count, and read its rating afterwards.

Invariant: afterwards the person's rows in ``dropped_postings`` are exactly the
postings still to be rated, inside their search, that the checks drop, one to a
posting however many boards list its job. A posting they let back has no row and
can be picked; one already scored is never dropped. An open posting with neither
a score nor a row is outside the search, or waiting for a later batch, or its
job is marked by the person or rated by a twin on another board, or it is an old
copy on a board nobody reads any more (``job_board.postings.duplicates`` has the last
three).

Invariant: a job is picked once, by the first board whose posting is inside the
search and kept by the checks. So both come before the choice of a board, never
after.

What it costs: every open title still to be rated is read on each run, and put
to the search and then the checks, so that the record is whole and a change to
the rules shows on the next one. For 10,000 open postings, none yet rated, that
is under two megabytes read, and half a second for a person with two titles and
one office. For a full profile it is three quarters of a second: 40 titles, 20
offices, 20 companies to move for, 100 skills and 50 words ruled out. Most of it
is the search's reading of titles and places. Measured on a laptop, with the
planner's statistics gathered and without. Descriptions, the bulk of a posting,
are read for the postings chosen alone.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from sqlalchemy import BigInteger, any_, delete, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_search.search import Outside, search_for
from job_board.models import DroppedPosting, Posting
from job_board.postings.duplicates import asked_for_first, one_board_each
from job_board.postings.pasted import pasted_postings
from job_board.profiles import Profile
from job_board.scoring.people import unscored_postings
from job_board.title_filters.checks import (
    Check,
    Drop,
    PostingHead,
    Seeker,
    by_language,
    by_level,
    by_own_words,
)
from job_board.title_filters.own_words import stored_words

# Every check, in the order they are asked; the first to drop a posting names why.
CHECKS: tuple[Callable[[Seeker], Check], ...] = (by_own_words, by_level, by_language)


@dataclass(frozen=True)
class ChosenPosting:
    """One posting to rate, with what the model is sent of it."""

    id: int
    title: str
    company: str
    company_is_the_board: bool  # the source named none, so the board's name stands in
    location: str | None
    workplace: str | None
    pay_summary: str | None
    source_level: str | None
    content_html: str | None = field(repr=False)


@dataclass(frozen=True)
class Selection:
    """One batch, and how many open postings were left out of it as outside the person's search."""

    postings: Sequence[ChosenPosting]
    outside: Counter[Outside]


@dataclass(frozen=True)
class OpenPosting(PostingHead):
    """A posting still to be rated: what the checks read, then what the choice of a board does."""

    job_key: str
    source: str
    board: str
    fresh: bool


@dataclass(frozen=True)
class Judged[Head: PostingHead]:
    """The postings to rate, before a board is picked for each job, and what keeps the rest out."""

    pasted: list[Head]
    kept: list[Head]
    outside: Counter[Outside]
    drops: dict[int, Drop]


def drops_among(seeker: Seeker, postings: Iterable[PostingHead]) -> dict[int, Drop]:
    """Each dropped posting's id, with the first reason to drop it."""
    checks = [make(seeker) for make in CHECKS]
    drops: dict[int, Drop] = {}
    for posting in postings:
        for check in checks:
            drop = check(posting)
            if drop is not None:
                drops[posting.id] = drop
                break
    return drops


async def left_to_rate(
    session: AsyncSession, person_id: int
) -> tuple[list[OpenPosting], list[OpenPosting]]:
    """The postings the person pasted that are to be rated, then those to be judged.

    Between them, every open posting left to rate for the person but the twins
    of the pasted ones. Each list is newest first.
    """
    left = [OpenPosting(*row) for row in await unscored_postings(session, person_id)]
    named = await pasted_postings(session, person_id)
    return asked_for_first(
        (head for head in left if head.id in named),
        (head for head in left if head.id not in named),
    )


def within_search[Head: PostingHead](
    profile: Profile, postings: Iterable[Head]
) -> tuple[list[Head], Counter[Outside]]:
    """The postings the person's titles and places reach, and how many each left outside."""
    search = search_for(profile)
    inside: list[Head] = []
    outside: Counter[Outside] = Counter()
    for posting in postings:
        reason = search.outside(posting.title, posting.company, posting.place, posting.workplace)
        if reason is None:
            inside.append(posting)
        else:
            outside[reason] += 1
    return inside, outside


def judged[Head: PostingHead](
    profile: Profile, own_words: tuple[str, ...], *, pasted: Iterable[Head], others: Iterable[Head]
) -> Judged[Head]:
    """Puts ``others`` to the person's search and then their checks, and ``pasted`` to neither."""
    inside, outside = within_search(profile, others)
    drops = drops_among(Seeker(profile, own_words), inside)
    kept = [head for head in inside if head.id not in drops]
    return Judged(list(pasted), kept, outside, drops)


async def _record(session: AsyncSession, person_id: int, drops: dict[int, Drop]) -> None:
    """Makes the person's dropped postings these and no others, writing only what changed."""
    rows = await session.execute(
        select(DroppedPosting.posting_id, DroppedPosting.kind, DroppedPosting.word).where(
            DroppedPosting.person_id == person_id
        )
    )
    before = {posting_id: (kind, word) for posting_id, kind, word in rows}
    gone = [posting_id for posting_id in before if posting_id not in drops]
    if gone:
        await session.execute(
            delete(DroppedPosting).where(
                DroppedPosting.person_id == person_id,
                DroppedPosting.posting_id == any_(literal(gone, ARRAY(BigInteger))),
            )
        )
    changed = [
        {"person_id": person_id, "posting_id": posting_id, "kind": drop.kind, "word": drop.word}
        for posting_id, drop in drops.items()
        if before.get(posting_id) != (drop.kind, drop.word)
    ]
    if changed:
        new_row = insert(DroppedPosting)
        # Its time stays: it has been out since it was first dropped.
        save = new_row.on_conflict_do_update(
            index_elements=[DroppedPosting.person_id, DroppedPosting.posting_id],
            set_={
                DroppedPosting.kind: new_row.excluded.kind,
                DroppedPosting.word: new_row.excluded.word,
            },
        )
        # Given as a list of rows, so no statement passes PostgreSQL's limit on parameters.
        await session.execute(save, changed)


async def whole_postings(session: AsyncSession, ids: Sequence[int]) -> dict[int, ChosenPosting]:
    """These postings, by id, with everything a model is told of one."""
    rows = await session.execute(
        select(
            Posting.id,
            Posting.title,
            Posting.company,
            Posting.company_name.is_(None),
            Posting.location,
            Posting.workplace,
            Posting.pay_summary,
            Posting.source_level,
            Posting.content_html,
        ).where(Posting.id.in_(ids))
    )
    return {row[0]: ChosenPosting(*row) for row in rows}


async def select_batch(
    session: AsyncSession, person_id: int, profile: Profile, limit: int
) -> Selection:
    """The first ``limit`` postings to rate, every drop recorded.

    The ones the person pasted come first, then the ones in their search that
    their checks keep, each newest first.
    """
    pasted, others = await left_to_rate(session, person_id)
    own_words = await stored_words(session, person_id)
    found = judged(profile, own_words, pasted=pasted, others=others)
    await _record(session, person_id, found.drops)
    # One board is picked for each job only now: picked before the search or the
    # checks, a posting they leave out would hold back its twin for good.
    chosen = [*found.pasted, *one_board_each(found.kept)][:limit]
    whole = await whole_postings(session, [head.id for head in chosen])
    return Selection([whole[head.id] for head in chosen], found.outside)
