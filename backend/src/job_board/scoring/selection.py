"""Which postings a batch rates: the person's pasted ones, then the newest that fit.

One fits when it is inside their search and their checks keep it.

Invariant: called under the person's scoring lock, in one transaction, so two
selections never write one person's drops at once.

Invariant: a posting the person pasted the link of must still be left to rate,
and it takes a place in the batch like any other. Its twins on other boards are
out of this batch, with no row and no count.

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

Descriptions, the bulk of a posting, are read for the postings chosen alone.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import BigInteger, any_, delete, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_search.search import Outside
from job_board.models import DroppedPosting
from job_board.postings.duplicates import one_board_each
from job_board.postings.left_to_rate import left_to_rate
from job_board.postings.reading import ChosenPosting, whole_postings
from job_board.profiles import Profile
from job_board.title_filters.checks import Drop
from job_board.title_filters.own_words import stored_words
from job_board.title_filters.search_and_checks import judged


@dataclass(frozen=True)
class Selection:
    """One batch, and how many open postings were left out of it as outside the person's search."""

    postings: Sequence[ChosenPosting]
    outside: Counter[Outside]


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
