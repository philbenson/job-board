"""Which postings a batch rates: the newest in the person's search that their checks keep.

A posting outside their search, by its title or its place, is counted and not
recorded: that is most of every board. A job on several boards is judged by the
one posting it would be rated by, so a job that only a later board marks remote
can be left out by the place the first board gives.

Invariant: called under the person's scoring lock, in one transaction, so two
selections never write one person's drops at once.

Invariant: afterwards the person's rows in ``dropped_postings`` are exactly the
open postings still to be rated, inside their search, that the checks drop
today. A posting they let back has no row and can be picked; one already scored
is never dropped.

What it costs: every open title is read and judged on each run, so that the
record is whole and a change to the rules shows on the next one. For 10,000
open postings that is about 400 kilobytes read and under a second for each
person, measured on a laptop. Descriptions, the bulk of a posting, are read for
the postings chosen alone.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from sqlalchemy import BigInteger, any_, delete, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import DroppedPosting, Posting
from job_board.profiles import Profile
from job_board.scoring.people import unscored_postings
from job_board.searches.search import Outside, search_for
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
    company_name: str | None
    location: str | None
    workplace: str | None
    pay_summary: str | None
    content_html: str | None = field(repr=False)


@dataclass(frozen=True)
class Selection:
    """One batch, and how many open postings were left out of it as outside the person's search."""

    postings: Sequence[ChosenPosting]
    outside: Counter[Outside]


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


async def open_heads(session: AsyncSession, person_id: int) -> list[PostingHead]:
    """Every open posting still to be rated for this person, newest first."""
    return [PostingHead(*row) for row in await unscored_postings(session, person_id)]


def within_search(
    profile: Profile, postings: Iterable[PostingHead]
) -> tuple[list[PostingHead], Counter[Outside]]:
    """The postings the person's titles and places reach, and how many each left outside."""
    search = search_for(profile)
    inside: list[PostingHead] = []
    outside: Counter[Outside] = Counter()
    for posting in postings:
        reason = search.outside(posting.title, posting.company, posting.place, posting.workplace)
        if reason is None:
            inside.append(posting)
        else:
            outside[reason] += 1
    return inside, outside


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


async def select_batch(
    session: AsyncSession, person_id: int, profile: Profile, limit: int
) -> Selection:
    """The newest ``limit`` in the person's search that their checks keep, every drop recorded."""
    heads, outside = within_search(profile, await open_heads(session, person_id))
    drops = drops_among(Seeker(profile, await stored_words(session, person_id)), heads)
    await _record(session, person_id, drops)
    chosen = [head for head in heads if head.id not in drops][:limit]
    rows = await session.execute(
        select(Posting.id, Posting.pay_summary, Posting.content_html).where(
            Posting.id.in_([head.id for head in chosen])
        )
    )
    bodies = {
        posting_id: (pay_summary, content_html) for posting_id, pay_summary, content_html in rows
    }
    postings = [
        ChosenPosting(
            head.id,
            head.title,
            head.company,
            head.place,
            head.workplace,
            *bodies.get(head.id, (None, None)),
        )
        for head in chosen
    ]
    return Selection(postings, outside)
