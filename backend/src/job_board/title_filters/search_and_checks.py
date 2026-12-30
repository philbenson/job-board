"""Puts postings to a person's search and then to their checks, and says what keeps the rest out.

The search is not a filter, but it stands here: a posting is put to it and then to the
checks. ``job_board.postings`` cannot hold the two, since the checks import from there what
a posting is.

A posting outside their search, by its title or its place, is counted and not
recorded: that is most of every board.

Invariant: a posting the person pasted the link of is put to neither the search
nor the checks, so nothing about its title or place keeps it out, and it is in
no count of what is outside.

What it costs: every open title still to be rated is read on each run, and put
to the search and then the checks, so that the record is whole and a change to
the rules shows on the next one. For 10,000 open postings, none yet rated, that
is under two megabytes read, and half a second for a person with two titles and
one office. For a full profile it is three quarters of a second: 40 titles, 20
offices, 20 companies to move for, 100 skills and 50 words ruled out. Most of it
is the search's reading of titles and places. Measured on a laptop, with the
planner's statistics gathered and without.
"""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from job_board.job_search.search import Outside, search_for
from job_board.postings.head import PostingHead
from job_board.profiles.profile import Profile
from job_board.title_filters.checks import Check, Drop, Seeker, by_language, by_level, by_own_words

# Every check, in the order they are asked; the first to drop a posting names why.
CHECKS: tuple[Callable[[Seeker], Check], ...] = (by_own_words, by_level, by_language)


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
