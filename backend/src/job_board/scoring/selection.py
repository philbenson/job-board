"""Which postings a batch rates: those the person asked for, then the newest that fit.

One fits when it is inside their search and their checks keep it.

Invariant: called under the person's scoring lock, in one transaction, as
``record_drops`` needs.

Invariant: a posting the person asked for, by its link or by adding its job with a
text, must still be left to rate, and it takes a place in the batch like any other.
Its twins on other boards are out of the batch, and are neither recorded as dropped
nor counted as outside the search.

Descriptions, the bulk of a posting, are read for the postings chosen alone.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from job_board.job_search.search import Outside
from job_board.postings.duplicates import one_board_each
from job_board.postings.left_to_rate import left_to_rate
from job_board.postings.reading import ChosenPosting, whole_postings
from job_board.profiles.profile import Profile
from job_board.title_filters.dropped import record_drops
from job_board.title_filters.ruled_out_words import stored_words
from job_board.title_filters.search_and_checks import judged


@dataclass(frozen=True)
class Selection:
    """One batch, and how many open postings were left out of it as outside the person's search."""

    postings: Sequence[ChosenPosting]
    outside: Counter[Outside]


async def select_batch(
    session: AsyncSession, person_id: int, profile: Profile, limit: int
) -> Selection:
    """The first ``limit`` postings to rate, with every drop recorded."""
    asked_for, others = await left_to_rate(session, person_id)
    own_words = await stored_words(session, person_id)
    found = judged(profile, own_words, asked_for=asked_for, others=others)
    await record_drops(session, person_id, found.drops)
    # One board is picked for each job only now: picked before the search or the
    # checks, a posting they leave out would hold back its twin for good.
    chosen = [*found.asked_for, *one_board_each(found.kept)][:limit]
    whole = await whole_postings(session, [head.id for head in chosen])
    return Selection([whole[head.id] for head in chosen], found.outside)
