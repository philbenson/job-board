"""One person's batch: up to BATCH_SIZE postings rated on that person's own key.

Invariants:

- One batch per person at a time: a batch holds the person's advisory lock,
  LOCK_CLASS and their id, on a connection kept for the batch. A batch that
  finds it held skips the person; that is not a failure. Two-key locks never
  collide with one-key ones, and the fetcher's take another first key.
- A batch whose lock's connection has closed, or answers from a session without
  the lock, has lost it, and another run may hold the person now: it stops
  before asking for a rating or recording anything more.
- No transaction is open while the model answers. The lock's connection runs
  without one, the postings are read in one short transaction before the
  first request, and each result is written in its own afterwards.
- The opened key lives in this module's locals and the model built from it,
  for one batch. It is never logged, raised, stored or passed anywhere else.
  A failure is logged by its kind alone, since an error's text may quote the
  request.
- No rating starts on a key that is no longer the person's, or that has failed
  since: each asks first whether the key the batch opened is still the one
  saved. A request already sent cannot be called back, and its answer is kept.
- No rating starts past the person's daily limit, ``daily_limit.DAILY_LIMIT``,
  which a batch reads once, when it picks its postings, under the person's lock.
- A posting the person's checks drop is recorded as dropped, in the transaction
  that picks the batch, and costs no request and no place in the batch.
- A posting outside the person's search costs none either and is not recorded:
  the batch's log line counts them, by title and by place. It counts postings,
  so a job outside on two boards is two.
- A posting is recorded once: each result is a row, unreadable replies included.
  A request that brought no result has a row in ``unrated_requests`` instead, and
  so counts toward the daily limit, but for a refusal that ``_cost_nothing``.
- A posting the provider refuses is passed over, so that one it will never take
  cannot keep every other from being rated. A second refusal with no reply
  between the two says something is wrong with more than the posting, and stops
  the batch as any other failure does.
- A batch stops when none of its first FIRST_REPLIES replies holds a rating. An
  unreadable reply is paid for and its posting never asked about again, so a
  change in how the model answers would otherwise use up every posting unsaid.
  A batch of fewer postings than that never stops for it.
- What a reply came to is counted, by ``usage.counting``, before anything is done
  with it, so one that is unreadable or can no longer be kept is counted too.
- A posting whose request gets no answer, for want of time or by a fault of the
  provider's own, is passed over once in a batch, and may have been paid for. The
  next answer, a refusal too, shows that the fault was not everyone's. A second
  such request stops the batch, and a batch that ends with no answer after the
  first has stopped on it, whatever else ended it. A lost connection is never
  passed over: it would meet every posting.
- Each posting that was refused or got no answer waits a day, the one that the
  batch stopped on too. Asked about again at once, two of them would stop every
  later batch before it reached the others. So does one at which this service or
  the company's client failed in a way nobody foresaw, since the fault may be in
  what the posting holds. Where its text could not be made, no request was sent,
  and it still counts as one of the day's.
- Where the caller can be cut off at a set time, as a scheduled function is, no
  rating starts without time for a whole one: a rating cut off midway would be
  paid for and lost.
- A person whose data was deleted while their batch ran ends it as nothing to do,
  never as a failure, whatever it was that stopped it: no other posting is sent,
  and the answer to the one that was out is not kept, since it has nobody to be
  kept for.
"""

import asyncio
import logging
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Literal

from sqlalchemy import ColumnElement, column, exists, func, select, table
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from job_board.job_search.search import Outside
from job_board.model_key.key_failures import failed_requests, failure_reason, mark_key_failure
from job_board.model_key.saved_key import SavedKey, still_saved_row
from job_board.model_key.scoring_stop import keep_scoring_stop, scoring_stop
from job_board.model_key.sealing import SealBroken, SealedUnderAnotherKey, open_sealed, sealed_with
from job_board.models import Score
from job_board.person_row import person_is_gone
from job_board.postings.posting_text import (
    MAX_DESCRIPTION_CHARACTERS,
    MAX_DESCRIPTION_TO_WRITE_FROM,
    posting_text,
)
from job_board.postings.unrated_requests import forget_older, keep_unrated
from job_board.profile_sections import Pay
from job_board.providers.provider import Provider, ReplyFailed
from job_board.scoring.daily_limit import ratings_left
from job_board.scoring.graph import rate
from job_board.scoring.model import (
    ModelFactory,
    Rating,
    RatingModel,
    rating_model,
    reply_seconds,
)
from job_board.scoring.people import Candidate, candidate, eligible_people
from job_board.scoring.profile_text import profile_text
from job_board.scoring.selection import ChosenPosting, select_batch
from job_board.usage.counting import counted

# Postings rated per person per run. It bounds one run; daily_limit bounds a day of them.
BATCH_SIZE = 25
# The first key of every lock scoring takes, the person's id the second. Its bytes spell "SCOR".
LOCK_CLASS = 0x53434F52
# A key sealed under another service key: the operator's to fix, since no key here will open.
NOT_SEALED_HERE = "not-sealed-with-this-service-key"
# Replies that all lack a rating before the prompt, the form or the client is to blame.
FIRST_REPLIES = 5
MARGIN_SECONDS = 15  # to record an answer and let go of the lock
# The reasons that may be one posting's alone, which only the next request tells. A reply
# that cannot be read is no answer either.
UNREADABLE = "unreadable-reply"
UNANSWERED = frozenset({"timed-out", "server-error", UNREADABLE})

log = logging.getLogger(__name__)

type End = Literal[
    "finished",
    "daily limit reached",
    "out of time",
    "locked",
    "skipped",
    "person gone",
    "stopped",
]


@dataclass(frozen=True)
class BatchResult:
    """How one person's batch went.

    Every way a batch can end. Only the last is a failure, for which the command
    exits 1; ``functions.scoring`` says which of its reasons fail a run.

    - ``finished``: every posting picked was asked about. Each has its row, an
      unreadable reply's included, but for those passed over: the ones that
      ``refused`` counts, and one whose request got no answer.
    - ``daily limit reached``: none was left to the person for now, so no request
      was made.
    - ``out of time``: too little was left to rate another, so the rest wait for
      the next run.
    - ``locked``: another run holds the person.
    - ``skipped``: nothing to do, or nothing more, with this key here, such as one
      sealed under another service key, or one removed, replaced or failed while
      the batch ran.
    - ``person gone``: everything kept of the person was deleted before the batch
      or while it ran.
    - ``stopped``: a failure, named by ``reason``, ended the batch early, or no
      request was answered after one that was passed over for want of an answer.

    The two named ``outside`` count the open postings, not the jobs, outside the
    person's search. Both are 0 as well when the batch ended before it read any.
    """

    person_id: int
    rated: int
    unreadable: int
    end: End
    reason: str | None = None
    outside_by_title: int = 0
    outside_by_place: int = 0
    refused: int = 0

    @property
    def failed(self) -> bool:
        return self.end == "stopped"

    @property
    def sealed_elsewhere(self) -> bool:
        return self.reason == NOT_SEALED_HERE


@dataclass
class _Tally:
    rated: int = 0
    unreadable: int = 0
    refused: int = 0
    outside: Counter[Outside] = field(default_factory=Counter)
    why_unanswered: str | None = None  # of the one request passed over with no answer
    answered_since: bool = True  # whether a later request was answered
    refused_last: bool = False  # whether the last answer was a refusal of its posting

    def result(self, person_id: int, end: End, reason: str | None = None) -> BatchResult:
        if end != "stopped" and not self.answered_since:
            end, reason = "stopped", self.why_unanswered
        return BatchResult(
            person_id,
            self.rated,
            self.unreadable,
            end,
            reason,
            outside_by_title=self.outside["title"],
            outside_by_place=self.outside["place"],
            refused=self.refused,
        )


class _Stopped(Exception):
    def __init__(self, reason: str | None, end: End = "stopped") -> None:
        super().__init__(reason)
        self.reason = reason
        self.end: End = end


def time_for_one_rating(provider: Provider) -> float:
    """The limit on one whole request, and the margin after it."""
    return reply_seconds(provider) + MARGIN_SECONDS


def _of_the_posting(reason: str) -> bool:
    """Whether ``failure_reason`` read a refusal as neither the key's, its credit's nor its limit's.

    Only of a request that is bad, too large or not to be processed, or of what it
    asked for, which OpenAI says with a 403 (its page on error codes, read on
    2026-12-25) or in a reply that came as a success: any other answer would meet
    every posting.
    """
    return reason.startswith(
        ("refused-400", "refused-413", "refused-422", "refused-403", "refused-200")
    )


def _posting_waits(reason: str) -> bool:
    """Whether the posting is left alone for a day, since what it holds may be the fault.

    An error that nobody foresaw, this service's own or the company's client's, stops the
    batch. Its posting would otherwise be first in the next one too, and stop every batch.
    """
    return _of_the_posting(reason) or reason in UNANSWERED or reason.startswith("unexpected: ")


# What a request is refused for before the model starts on it, beside a refusal's bare status.
_REFUSED_UNREAD = frozenset(
    {
        "rejected",
        "not-permitted",
        "no-credit",
        "spend-limit",
        "rate-limited",
        "billing-or-country",
        "country-refused",
        "model-not-found",
    }
)


def _cost_nothing(error: Exception, reason: str) -> bool:
    """Whether the request was refused before the model started on it, and not for its posting.

    It is then counted nowhere: a run comes every quarter of an hour, and a day of runs
    refused for a limit or a missing model would use up the daily limit with nothing
    rated. What this does not know is counted, since the provider may have billed it. So
    is a reply that began and then failed, whatever reason it is given, and a refusal of
    the posting, whose row makes the posting wait.
    """
    if isinstance(error, ReplyFailed) or _of_the_posting(reason):
        return False
    return reason in _REFUSED_UNREAD or reason.startswith(("blocked-", "refused-4"))


def _pass_over(tally: _Tally, person_id: int, posting_id: int, reason: str) -> None:
    """Note the failed posting as passed over, or stop the batch where it may not be."""
    if _of_the_posting(reason) and not tally.refused_last:
        tally.refused += 1
        tally.answered_since = tally.refused_last = True  # a refusal is an answer
    elif reason in UNANSWERED and tally.why_unanswered is None:
        tally.why_unanswered = reason
        tally.answered_since = False
    elif reason in UNANSWERED and tally.why_unanswered == UNREADABLE and not tally.answered_since:
        raise _Stopped(UNREADABLE) from None  # the one of the two that time does not mend
    else:
        raise _Stopped(reason) from None
    log.warning("person %d, posting %d: passed over: %s", person_id, posting_id, reason)


async def _record(
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    posting_id: int,
    rating: Rating | None,
    pay: Pay | None,
    model: str,
) -> None:
    """Write the rating, or that there was none, with a pay ask only ``pay`` allows."""
    ask = None if rating is None else rating.ask_within(pay)
    if rating is not None and rating.pay_ask is not None and ask is None and pay is not None:
        # No figure in it: the floor is the person's, and the ask is drawn from it.
        log.info(
            "person %d, posting %d: pay ask left out, "
            "below the person's floor, above the top of the posted pay or far above their own ask",
            person_id,
            posting_id,
        )
    details = (
        {} if rating is None else {**rating.model_dump(exclude={"score", "reason"}), "pay_ask": ask}
    )
    async with sessionmaker() as session, session.begin():
        await session.execute(
            insert(Score)
            .values(
                person_id=person_id,
                posting_id=posting_id,
                outcome="unreadable" if rating is None else "scored",
                score=None if rating is None else rating.score,
                reason=None if rating is None else rating.reason,
                model=model,
                **details,
            )
            .on_conflict_do_nothing(index_elements=["person_id", "posting_id"])
        )


def _holds_the_lock(person_id: int) -> ColumnElement[bool]:
    """Whether the session that answers is the one that holds the person's lock.

    The lock itself is asked for, since behind a pooler that shares sessions
    between its clients a connection can answer from another session than the one
    that took it.
    """
    held = exists().where(
        column("pid") == func.pg_backend_pid(),
        column("locktype") == "advisory",
        # A two-key lock's keys, and the mark that it has two.
        column("classid") == LOCK_CLASS,
        column("objid") == person_id,
        column("objsubid") == 2,
    )
    return held.select_from(table("pg_locks"))


async def _still_locked(lock: AsyncConnection, person_id: int) -> bool:
    """Whether the lock's connection still answers, from a session that holds the lock."""
    try:
        return bool(await lock.scalar(select(_holds_the_lock(person_id))))
    except Exception:  # a closed connection fails in the driver's own way
        return False


async def _key_still_saved(lock: AsyncConnection, person_id: int, key: SavedKey) -> bool:
    """Whether the key this batch opened is still the person's, with no failure recorded.

    Asked of the lock's own connection, with the lock, so that a batch without it
    stops here and pays for no rating that it may not keep.
    """
    saved = exists().where(*still_saved_row(person_id, key))
    try:
        answer = await lock.execute(select(saved, _holds_the_lock(person_id)))
        still_saved, locked = answer.one()
    except Exception:
        if await _still_locked(lock, person_id):
            raise
        raise _Stopped("lost-the-lock") from None
    if not locked:
        raise _Stopped("lost-the-lock")
    return bool(still_saved)


async def _unlock(lock: AsyncConnection, person_id: int) -> None:
    """Let go of the person's lock, or end a session that turns out not to hold it.

    Ended rather than handed back to the pool, so that whatever else the session
    holds ends with it.
    """
    try:
        if not await lock.scalar(select(func.pg_advisory_unlock(LOCK_CLASS, person_id))):
            log.error("person %d: the lock was not held at its release", person_id)
            await lock.invalidate()
    except Exception as error:  # a lost connection took the lock with it
        log.warning("person %d: could not let go of the lock: %s", person_id, type(error).__name__)


def text_to_rate(posting: ChosenPosting) -> str:
    """What a model is sent of one posting to rate it, or to answer a question about it."""
    return _text(posting, MAX_DESCRIPTION_CHARACTERS)


def text_to_write_from(posting: ChosenPosting) -> str:
    """What a model is sent of the one posting that it writes about, with more of a long one.

    A kept brief says that its posting has changed once this gives another text of it.
    """
    return _text(posting, MAX_DESCRIPTION_TO_WRITE_FROM)


async def read_apart(text: Callable[[ChosenPosting], str], posting: ChosenPosting) -> str:
    """One of the two texts above, made in a thread of its own.

    For wherever a person waits for it. The HTML of a very long posting can take seconds to
    read, and everyone else would wait for that too.
    """
    return await asyncio.to_thread(text, posting)


def _text(posting: ChosenPosting, longest_description: int) -> str:
    """The posting's text, from every column that says something of it."""
    return posting_text(
        title=posting.title,
        company=posting.company,
        company_is_the_board=posting.company_is_the_board,
        location=posting.location,
        workplace=posting.workplace,
        pay_summary=posting.pay_summary,
        source_level=posting.source_level,
        content_html=posting.content_html,
        longest_description=longest_description,
    )


async def _rate_batch(
    lock: AsyncConnection,
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    tally: _Tally,
    *,
    service_key: bytes,
    model_factory: ModelFactory | None,
    time_left: Callable[[], float] | None,
) -> None:
    async with sessionmaker() as session, session.begin():
        found = await candidate(session, person_id)
        if found is not None:  # and so their row is held, as whoever deletes theirs must
            await forget_older(session, person_id)
        left = await ratings_left(session, person_id)
        # With none left it still picks, for the drops it records and the count outside.
        selection = (
            None
            if found is None
            else await select_batch(session, person_id, found.profile, min(BATCH_SIZE, left))
        )
    if found is None or selection is None:
        # The key or the titles went since the run listed this person.
        raise _Stopped("no-longer-eligible", end="skipped")
    tally.outside = selection.outside
    if not sealed_with(found.key.sealed, service_key=service_key):
        # Sealed under another service key, or too short to name one: not ours to open.
        raise _Stopped(NOT_SEALED_HERE, end="skipped")
    if left == 0:
        raise _Stopped(None, end="daily limit reached")
    if not selection.postings:
        return
    provider = found.key.provider
    try:
        key = open_sealed(found.key.sealed, person_id, provider.code, service_key=service_key)
    except SealedUnderAnotherKey:
        raise _Stopped(NOT_SEALED_HERE, end="skipped") from None
    except SealBroken:
        raise _Stopped("unopenable") from None
    opening = (model_factory or partial(rating_model, provider))(key)
    del key
    # Opened before the time left is first read: a process's first model of a provider
    # waits here for its client to load, which takes nothing from the time a rating is given.
    async with opening as model:
        await _rate_each(lock, sessionmaker, found, selection.postings, model, tally, time_left)


async def _rate_each(
    lock: AsyncConnection,
    sessionmaker: async_sessionmaker[AsyncSession],
    found: Candidate,
    postings: Sequence[ChosenPosting],
    model: RatingModel,
    tally: _Tally,
    time_left: Callable[[], float] | None,
) -> None:
    person_id, provider = found.person_id, found.key.provider
    # Rendered once, from the profile read above, so every posting in the batch
    # is sent the same system block and all but the first can read it cached.
    profile = profile_text(found.profile)
    for posting in postings:
        if time_left is not None and time_left() < time_for_one_rating(provider):
            raise _Stopped(None, end="out of time")
        if not await _key_still_saved(lock, person_id, found.key):
            raise _Stopped("key-changed", end="skipped")
        try:
            text = text_to_rate(posting)
            async with counted(sessionmaker, person_id, "scoring", provider):
                rating = await rate(provider, model, profile, text)
        except failed_requests(provider) as error:
            reason, failure = failure_reason(provider, error)
            if not _cost_nothing(error, reason):
                await keep_unrated(
                    sessionmaker,
                    person_id,
                    posting.id,
                    reason,
                    posting_waits=_posting_waits(reason),
                )
            if failure is not None:
                await mark_key_failure(sessionmaker, person_id, found.key, failure)
            if (stop := scoring_stop(reason)) is not None:
                await keep_scoring_stop(sessionmaker, person_id, found.key, stop)
            _pass_over(tally, person_id, posting.id, reason)
            continue
        except Exception as error:
            kind = f"unexpected: {type(error).__name__}"
            await keep_unrated(
                sessionmaker, person_id, posting.id, kind, posting_waits=_posting_waits(kind)
            )
            raise
        tally.answered_since, tally.refused_last = True, False
        if rating == "cut-off":
            # One line each, quoting nothing: mostly the sign that MAX_TOKENS is too low.
            log.warning("person %d, posting %d: reply cut off", person_id, posting.id)
        if not await _still_locked(lock, person_id):
            await keep_unrated(
                sessionmaker, person_id, posting.id, "lost-the-lock", posting_waits=False
            )
            raise _Stopped("lost-the-lock")
        scored = rating if isinstance(rating, Rating) else None
        try:
            await _record(
                sessionmaker, person_id, posting.id, scored, found.profile.pay, provider.model
            )
        except Exception:
            # Paid for and lost, so it is counted; the first fault is the one to report.
            with suppress(Exception):
                await keep_unrated(
                    sessionmaker, person_id, posting.id, "not-recorded", posting_waits=False
                )
            raise
        if scored is None:
            tally.unreadable += 1
        else:
            tally.rated += 1
        if tally.rated + tally.unreadable == 1:  # the key answers again
            await keep_scoring_stop(sessionmaker, person_id, found.key, None)
        if tally.rated == 0 and tally.unreadable == FIRST_REPLIES:
            raise _Stopped("unusable-replies")


async def _is_gone(sessionmaker: async_sessionmaker[AsyncSession], person_id: int) -> bool:
    """Whether the person's data is known to be deleted; False when the database will not say."""
    try:
        async with sessionmaker() as session:
            return await person_is_gone(session, person_id)
    except Exception:
        return False  # what ended the batch is still what there is to report


def _logged(result: BatchResult) -> BatchResult:
    end = result.end if result.reason is None else f"{result.end}: {result.reason}"
    if result.refused:
        end = f"{result.refused} refused, {end}"
    if result.outside_by_title or result.outside_by_place:
        end += (
            f" (postings outside their search: {result.outside_by_title} by title, "
            f"{result.outside_by_place} by place)"
        )
    log.log(
        logging.WARNING if result.failed or result.sealed_elsewhere else logging.INFO,
        "person %d: %d rated, %d unreadable, %s",
        result.person_id,
        result.rated,
        result.unreadable,
        end,
    )
    return result


async def score_person(
    engine: AsyncEngine,
    sessionmaker: async_sessionmaker[AsyncSession],
    person_id: int,
    *,
    service_key: bytes,
    model_factory: ModelFactory | None,
    time_left: Callable[[], float] | None = None,
) -> BatchResult:
    """Rate up to BATCH_SIZE of this person's unscored open postings, and log how it went.

    Fewer when less than that is left of their daily limit.

    ``time_left`` gives the seconds until the caller is cut off; without it
    nothing cuts the batch off, as when the scoring command runs it.
    """
    tally = _Tally()
    # The connection is taken in here too, so that one the database refuses ends this
    # person's batch and not the run.
    try:
        async with engine.connect() as connection:
            lock = await connection.execution_options(isolation_level="AUTOCOMMIT")
            if not await lock.scalar(select(func.pg_try_advisory_lock(LOCK_CLASS, person_id))):
                return _logged(BatchResult(person_id, 0, 0, "locked"))
            try:
                await _rate_batch(
                    lock,
                    sessionmaker,
                    person_id,
                    tally,
                    service_key=service_key,
                    model_factory=model_factory,
                    time_left=time_left,
                )
            finally:
                await _unlock(lock, person_id)
    except _Stopped as stopped:
        result = tally.result(person_id, stopped.end, stopped.reason)
    except Exception as error:  # named by kind only: its text may quote the key
        result = tally.result(person_id, "stopped", f"unexpected: {type(error).__name__}")
    else:
        result = tally.result(person_id, "finished")
    if result.end != "finished" and await _is_gone(sessionmaker, person_id):
        # A deletion shows as a rating the database will not take, or as a key no longer saved.
        result = replace(result, end="person gone", reason=None)
    return _logged(result)


async def score_everyone(
    engine: AsyncEngine,
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    service_key: bytes,
    model_factory: ModelFactory | None,
) -> list[BatchResult]:
    """One batch for each person to be scored, in order of id."""
    async with sessionmaker() as session:
        people = await eligible_people(session)
    return [
        await score_person(
            engine, sessionmaker, person, service_key=service_key, model_factory=model_factory
        )
        for person in people
    ]
