"""Rating a labeled file's postings by the service's own steps, with no database.

Which postings are rated, what the model is sent of each and how its answer is
read are the service's own functions, given the row it would have read. Two
things differ, both because a person labeled these postings to have each one
rated: a job written twice in the file is rated twice, where the service picks
one of its boards, and a run goes on past more failed requests than a batch
does, until ``FAILURES_IN_A_ROW`` come together, the key itself fails, or a
request fails in a way the run does not know.

Invariant: nothing here is traced, even when the code that calls it is. The
postings and labels may be a real person's, and LangSmith is never sent them.
"""

import logging
from collections import Counter
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from functools import cached_property

from langchain_core.callbacks import UsageMetadataCallbackHandler, get_usage_metadata_callback
from langsmith import tracing_context

from job_board.evaluation.ratings.labeled_set import LabeledPosting, LabeledSet
from job_board.evaluation.settings import MEASURED
from job_board.job_search.search import Outside
from job_board.model_key.key_failures import failed_requests, failure_reason
from job_board.postings.reading import text_to_rate
from job_board.profiles.profile_text import profile_text
from job_board.scoring.graph import NoRating, rate
from job_board.scoring.model import Rating, RatingModel
from job_board.title_filters.search_and_checks import judged

# One failure may pass; this many together will not, and each could take the whole timeout.
FAILURES_IN_A_ROW = 3

_OUTSIDE: dict[Outside, str] = {
    "title": "its title is outside the titles searched for",
    "place": "its place is outside the places searched in",
}

log = logging.getLogger(__name__)


def _left_out(labeled: LabeledSet) -> dict[int, str]:
    """The postings the service would never send to the model, by number, each with why."""
    reasons: dict[int, str] = {}
    for number, posting in labeled.numbered:
        # One at a time, since what the search leaves out is counted and not named.
        head = [posting.as_head(number)]
        pasted, others = (head, []) if posting.pasted else ([], head)
        found = judged(labeled.profile, labeled.own_words, pasted=pasted, others=others)
        for reason in found.outside:
            reasons[number] = _OUTSIDE[reason]
        for drop in found.drops.values():
            reasons[number] = f'{drop.kind}: "{drop.word}"'
    return reasons


@dataclass(frozen=True)
class Plan:
    """What a run will do, known before the first call."""

    labeled: LabeledSet
    times: int = 1  # how often each posting is rated

    @cached_property
    def left_out(self) -> Mapping[int, str]:
        return _left_out(self.labeled)

    @property
    def to_rate(self) -> list[int]:
        return [number for number, _ in self.labeled.numbered if number not in self.left_out]

    @property
    def calls(self) -> int:
        return len(self.to_rate) * self.times


@dataclass(frozen=True)
class Rated:
    number: int  # the posting's place in the file, from 1
    run: int
    rating: Rating


@dataclass(frozen=True)
class Tokens:
    """What the answers say was used. ``read`` counts the cached ones too."""

    read: int
    cached: int
    written: int


@dataclass
class Outcomes:
    """What came of the calls made so far."""

    calls: int
    rated: list[Rated] = field(default_factory=list)
    no_rating: Counter[NoRating] = field(default_factory=Counter)
    failed: Counter[str] = field(default_factory=Counter)  # by the kind of failure
    tokens: Tokens | None = None

    @property
    def never_answered(self) -> int:
        """Calls planned that were not made, and the one under way when a run is interrupted."""
        return self.calls - len(self.rated) - self.no_rating.total() - self.failed.total()

    @property
    def whole(self) -> bool:
        """True when every call planned was made and answered, with a rating or without."""
        return not self.failed and not self.never_answered


def _tokens(usage: UsageMetadataCallbackHandler) -> Tokens | None:
    used = usage.usage_metadata.values()
    if not used:
        return None
    return Tokens(
        read=sum(each["input_tokens"] for each in used),
        cached=sum(each.get("input_token_details", {}).get("cache_read", 0) for each in used),
        written=sum(each["output_tokens"] for each in used),
    )


async def _rate_each(plan: Plan, model: RatingModel, outcomes: Outcomes) -> None:
    postings: dict[int, LabeledPosting] = dict(plan.labeled.numbered)
    # Rendered once, as for a batch, so all but the first call can read it cached.
    profile = profile_text(plan.labeled.profile)
    failures = 0
    # The whole file and then the whole file again, so a run is one batch's worth of answers.
    for run in range(1, plan.times + 1):
        for number in plan.to_rate:
            text = text_to_rate(postings[number].as_chosen(number))
            try:
                rating = await rate(MEASURED, model, profile, text)
            except failed_requests(MEASURED) as error:
                reason, key_failure = failure_reason(MEASURED, error)
                outcomes.failed[reason] += 1
                log.error("posting %d: the request failed: %s", number, reason)
                failures += 1
                if key_failure is not None or failures == FAILURES_IN_A_ROW:
                    return
                continue
            except Exception as error:  # named by kind only: its text may quote the key
                reason = f"unexpected: {type(error).__name__}"
                outcomes.failed[reason] += 1
                log.error("posting %d: the request failed: %s", number, reason)
                return
            failures = 0
            if isinstance(rating, Rating):
                outcomes.rated.append(Rated(number, run, rating))
            else:
                outcomes.no_rating[rating] += 1


async def rate_labeled(
    plan: Plan, opening: AbstractAsyncContextManager[RatingModel], outcomes: Outcomes
) -> None:
    """Makes the calls of ``plan``, one at a time, adding to ``outcomes`` as each is answered.

    Whatever ends it, ``outcomes`` then holds what was paid for.
    """
    with tracing_context(enabled=False), get_usage_metadata_callback() as usage:
        try:
            async with opening as model:
                await _rate_each(plan, model, outcomes)
        finally:
            outcomes.tokens = _tokens(usage)
