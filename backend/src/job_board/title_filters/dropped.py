"""The record of the postings that a person's checks drop, as their last batch found them.

What the person is shown of it is in ``preview.py``.

Invariant: after a batch the person's rows in ``dropped_postings`` are exactly the
postings still to be rated, inside their search, that the checks drop, one to a
posting however many boards list its job. A posting they pasted the link of has none,
and neither have its twins. A posting the checks let back has no row and can be
picked; one already scored is never dropped. An open posting with neither a score nor
a row is outside the search, or waiting for a later batch, or its job is marked by the
person or rated by a twin on another board, or it is an old copy on a board nobody
reads any more (``job_board.postings.duplicates`` has the last three).

Invariant: all the drops are given at once, under the person's scoring lock and in the
transaction that chooses what to rate, so two batches never write one person's drops at once.
"""

from sqlalchemy import BigInteger, any_, delete, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import DroppedPosting
from job_board.title_filters.checks import Drop


async def record_drops(session: AsyncSession, person_id: int, drops: dict[int, Drop]) -> None:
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
