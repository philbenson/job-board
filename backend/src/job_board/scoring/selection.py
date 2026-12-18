"""Which postings a batch rates: the newest open ones that the person's checks keep."""

from collections.abc import Callable, Iterable

from job_board.title_filters.checks import (
    Check,
    Drop,
    PostingHead,
    Seeker,
    by_language,
    by_level,
    by_own_words,
)

# Every check, in the order they are asked; the first to drop a posting names why.
CHECKS: tuple[Callable[[Seeker], Check], ...] = (by_own_words, by_level, by_language)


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
