"""How far a set of ratings agrees with a person's own labels, in plain arithmetic.

A posting rated several times counts once for each rating, since each is one
answer the service might have given; a rating that never came is not here at
all, so it is never counted as a disagreement.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import combinations

from job_board.scoring.model import MAX_FIT, MAX_SCORE, MIN_SCORE

GOOD = 4  # the label, and the score, from which a posting is a lead worth applying to

_LAST = -1.0  # below a fit of 0


@dataclass(frozen=True)
class Compared:
    """One rating of one posting, beside the person's label for it."""

    number: int  # the posting's place in the file, from 1
    run: int
    label: int
    score: int
    fit: int | None  # null when the reply's fit broke its rule or stood too far from its score

    @property
    def distance(self) -> int:
        return abs(self.score - self.label)

    @property
    def order_mark(self) -> float:
        """Where the rating stands among others: its fit, or else what its score stands for.

        A rating of MIN_SCORE stands below every other, whatever its fit. The
        leads list keeps both rules, but for a job the person starred, in the
        SQL of ``job_board.leads.rank``, which shares that number with this copy
        and nothing else; its order also counts newness, pay and place, which
        are not here.
        """
        if self.score == MIN_SCORE:
            return _LAST
        if self.fit is not None:
            return self.fit
        return MAX_FIT * (self.score - MIN_SCORE) / (MAX_SCORE - MIN_SCORE)


@dataclass(frozen=True)
class Share:
    """``count`` out of ``of``. A tie counts as half, so the count may hold one."""

    count: float
    of: int


def _share(answers: Iterable[float]) -> Share:
    listed = list(answers)
    return Share(sum(listed), len(listed))


def equal(ratings: Sequence[Compared]) -> Share:
    return _share(each.distance == 0 for each in ratings)


def within_one(ratings: Sequence[Compared]) -> Share:
    return _share(each.distance <= 1 for each in ratings)


def best_fixed_answer(
    ratings: Sequence[Compared], share: Callable[[Sequence[Compared]], Share]
) -> tuple[int, Share]:
    """The score that, given to every posting, would do best by ``share``, and how it does.

    A model that read nothing could do as well, so this is what ``share`` is
    judged against. Of two scores that do as well, the lower one is given.
    """
    fixed = {
        score: share([replace(each, score=score) for each in ratings])
        for score in range(MIN_SCORE, MAX_SCORE + 1)
    }
    best = max(fixed, key=lambda score: fixed[score].count)
    return best, fixed[best]


def mean_distance(ratings: Sequence[Compared]) -> float | None:
    """How far a rating stands from its label, on average; None when there is none."""
    return sum(each.distance for each in ratings) / len(ratings) if ratings else None


def mean_lean(ratings: Sequence[Compared]) -> float | None:
    """The same with its sign: above zero the ratings run high, below it low."""
    return sum(each.score - each.label for each in ratings) / len(ratings) if ratings else None


def good_labels_found(ratings: Sequence[Compared]) -> Share:
    """Of the good labels, how many were rated good; the rest are leads missed."""
    return _share(each.score >= GOOD for each in ratings if each.label >= GOOD)


def good_ratings_deserved(ratings: Sequence[Compared]) -> Share:
    """Of the good ratings, how many were labeled good; the rest waste the person's time."""
    return _share(each.label >= GOOD for each in ratings if each.score >= GOOD)


def _in_order(one: Compared, other: Compared) -> float:
    """1 when the marks stand as the labels do, 0 when the other way round, half for a tie."""
    high, low = (one, other) if one.label > other.label else (other, one)
    if high.order_mark == low.order_mark:
        return 0.5
    return float(high.order_mark > low.order_mark)


def same_order(ratings: Sequence[Compared]) -> Share:
    """Of every two postings with different labels, rated in one run, those put in their order."""
    runs: dict[int, list[Compared]] = defaultdict(list)
    for each in ratings:
        runs[each.run].append(each)
    return _share(
        _in_order(one, other)
        for run in runs.values()
        for one, other in combinations(run, 2)
        if one.label != other.label
    )


def without_a_fit(ratings: Sequence[Compared]) -> int:
    """How many ratings are ordered by their score, having no fit."""
    return sum(each.fit is None for each in ratings)


@dataclass(frozen=True)
class Moved:
    """How far the ratings of one posting lie apart, over the postings rated more than once."""

    same_score: Share  # the postings given one score every time
    furthest_score: int
    with_two_fits: int  # the postings the two figures below come from
    # Between the highest and the lowest fit of a posting; None when none has two.
    mean_fit: float | None
    furthest_fit: int | None


def moved(ratings: Sequence[Compared]) -> Moved | None:
    """None when no posting was rated more than once."""
    postings: dict[int, list[Compared]] = defaultdict(list)
    for each in ratings:
        postings[each.number].append(each)
    again = [each for each in postings.values() if len(each) > 1]
    if not again:
        return None
    scores = [[each.score for each in posting] for posting in again]
    score_spreads = [max(each) - min(each) for each in scores]
    fits = [[each.fit for each in posting if each.fit is not None] for posting in again]
    fit_spreads = [max(each) - min(each) for each in fits if len(each) > 1]
    return Moved(
        same_score=_share(spread == 0 for spread in score_spreads),
        furthest_score=max(score_spreads),
        with_two_fits=len(fit_spreads),
        mean_fit=sum(fit_spreads) / len(fit_spreads) if fit_spreads else None,
        furthest_fit=max(fit_spreads, default=None),
    )
