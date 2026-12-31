"""One person's batch: up to BATCH_SIZE postings rated on that person's own key.

Invariants:

- One batch per person at a time: a batch holds the person's advisory lock,
  LOCK_CLASS and their id, on a connection kept for the batch. A batch that
  finds it held skips the person; that is not a failure. Two-key locks never
  collide with one-key ones, and the fetcher's take another first key.
- A batch whose lock's connection has closed, or answers from a session without
  the lock, has lost it, and another run may hold the person now: it stops
  before asking for a rating or recording one.
- No transaction is open while the model answers. The lock's connection runs
  without one, the postings are chosen in one short transaction before the first
  request, each is read again in one before its own request, and each result is
  written in its own afterwards.
- A posting is asked about only while it is still left to rate. The batch passes over
  one that closed or was marked after it was picked, one that now has the words of a
  job rated on another board, and a job of the person's own whose text they took away.
  One corrected in any other way is rated as it then reads.
- A job that its person removes while the batch runs does not end it: the job is not
  asked about, or its answer is not kept.
- The opened key lives in this module's locals and the model built from it,
  for one batch. It is never logged, raised, stored or passed anywhere else.
  A failure is logged by its kind alone, since an error's text may quote the
  request.
- No rating starts on a key that is no longer the person's, or that has failed
  since. A request already sent cannot be called back, and its answer is kept.

``selection.py`` says which postings a batch rates, ``daily_limit.py`` how many,
``failed_ratings.py`` what a failed request says of its posting, and
``postings/unrated_requests.py`` which failed requests count toward the limit and
which postings wait a day.
"""

import logging
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import datetime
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
from job_board.postings.left_to_rate import is_left_to_rate
from job_board.postings.reading import (
    ChosenPosting,
    is_there_to_stay,
    text_to_rate,
    whole_postings,
)
from job_board.postings.unrated_requests import forget_older, keep_unrated
from job_board.profiles.profile_text import profile_text
from job_board.profiles.sections import Pay
from job_board.providers.provider import Provider
from job_board.scoring.daily_limit import ratings_left
from job_board.scoring.failed_ratings import (
    UNANSWERED,
    UNREADABLE,
    cost_nothing,
    of_the_posting,
    posting_waits,
)
from job_board.scoring.graph import rate
from job_board.scoring.model import (
    ModelFactory,
    Rating,
    RatingModel,
    rating_model,
    reply_seconds,
)
from job_board.scoring.selection import select_batch
from job_board.scoring.who_is_scored import Candidate, candidate, eligible_people
from job_board.usage.counting import counted

BATCH_SIZE = 25
# The first key of every lock scoring takes, the person's id the second. Its bytes spell "SCOR".
LOCK_CLASS = 0x53434F52
# A key sealed under another service key, which nothing here can open: the operator's to fix.
NOT_SEALED_HERE = "not-sealed-with-this-service-key"
# How many replies without a rating, at the start of a batch, stop it: the prompt, the form or
# the client is then to blame. Each was paid for and its posting is never asked about again, so
# batch after batch would use up every posting with nobody told.
FIRST_REPLIES = 5
MARGIN_SECONDS = 15  # to record an answer and let go of the lock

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

    Only ``stopped`` is a failure, for which the command exits 1; ``functions.scoring``
    says which of its reasons fail a run.

    - ``finished``: every posting picked was asked about, if it was still left to rate
      when its turn came. Each has its row, but for those passed over: the ones that
      ``refused`` counts, and one whose request got no answer. A posting that was no
      longer left to rate has no row and no count here, and neither has a job that its
      person removed meanwhile.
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

    The two named ``outside`` count postings, not jobs: one that is outside on two
    boards is two. Both are 0 as well when the batch ended before it read any.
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
        # No request was answered after the one passed over, so its fault may be everyone's,
        # whatever else ended the batch.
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
    return reply_seconds(provider) + MARGIN_SECONDS


def _pass_over(tally: _Tally, person_id: int, posting_id: int, reason: str) -> None:
    """Go on to the next posting, or stop the batch.

    A refusal is passed over, so that a posting the provider will never take cannot keep the
    others from being rated. A second one with no reply between the two says that something is
    wrong with more than the posting. A request that got no answer is passed over once in a
    batch: the next answer, a refusal too, shows that the fault was not everyone's. A lost
    connection never is, since it would meet every posting.
    """
    if of_the_posting(reason) and not tally.refused_last:
        tally.refused += 1
        tally.answered_since = tally.refused_last = True  # a refusal is an answer
    elif reason in UNANSWERED and tally.why_unanswered is None:
        tally.why_unanswered = reason
        tally.answered_since = False
    elif reason in UNANSWERED and tally.why_unanswered == UNREADABLE and not tally.answered_since:
        # The earlier reason is told, whatever this one is: time does not mend a reply that the
        # client cannot read.
        raise _Stopped(UNREADABLE) from None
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
    read_at: datetime,
) -> bool:
    """Write the rating, or that there was none, with its pay ask only where ``pay`` allows it.

    It is dated ``read_at``, when its posting was read. A correction made while the model
    answered is then later than the rating, which was made without it.

    False, with nothing written, when the person has removed the job.
    """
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
        if not await is_there_to_stay(session, posting_id):
            return False
        await session.execute(
            insert(Score)
            .values(
                person_id=person_id,
                posting_id=posting_id,
                outcome="unreadable" if rating is None else "scored",
                score=None if rating is None else rating.score,
                reason=None if rating is None else rating.reason,
                model=model,
                scored_at=read_at,
                **details,
            )
            .on_conflict_do_nothing(index_elements=["person_id", "posting_id"])
        )
    return True


def _holds_the_lock(person_id: int) -> ColumnElement[bool]:
    """Whether the session that answers is the one that holds the person's lock.

    Behind a pooler that shares sessions between its clients, a connection can
    answer from another session than the one that took the lock.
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
        if found is not None:  # so their row is held, as it must be to delete others of theirs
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
        # Or its seal is of another version, or too short to name a key: each reads the same.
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
    del key  # or an error raised while the model is used would carry it in this frame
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
    # Rendered once: only the same words in every request can be read from the model's cache.
    profile = profile_text(found.profile)
    for chosen in postings:
        # A rating cut off midway would be paid for and lost.
        if time_left is not None and time_left() < time_for_one_rating(provider):
            raise _Stopped(None, end="out of time")
        if not await _key_still_saved(lock, person_id, found.key):
            raise _Stopped("key-changed", end="skipped")
        async with sessionmaker() as session:
            # The time the transaction began, and so never later than the reading.
            read_at = (await session.execute(select(func.now()))).scalar_one()
            posting = (await whole_postings(session, [chosen.id])).get(chosen.id)
            # Asked after the read. The other way round, a text taken away in between would
            # leave a posting to send that has none.
            left = await is_left_to_rate(session, person_id, chosen.id)
        if posting is None or not left:
            continue
        try:
            text = text_to_rate(posting)
            async with counted(sessionmaker, person_id, "scoring", provider):
                rating = await rate(provider, model, profile, text)
        except failed_requests(provider) as error:
            reason, failure = failure_reason(provider, error)
            if not cost_nothing(error, reason):
                await keep_unrated(
                    sessionmaker,
                    person_id,
                    posting.id,
                    reason,
                    posting_waits=posting_waits(reason),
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
                sessionmaker, person_id, posting.id, kind, posting_waits=posting_waits(kind)
            )
            raise
        tally.answered_since, tally.refused_last = True, False
        if rating == "cut-off":
            # One line each, quoting nothing of the reply.
            log.warning("person %d, posting %d: reply cut off", person_id, posting.id)
        if not await _still_locked(lock, person_id):
            await keep_unrated(
                sessionmaker, person_id, posting.id, "lost-the-lock", posting_waits=False
            )
            raise _Stopped("lost-the-lock")
        scored = rating if isinstance(rating, Rating) else None
        try:
            recorded = await _record(
                sessionmaker,
                person_id,
                posting.id,
                scored,
                found.profile.pay,
                provider.model,
                read_at,
            )
        except Exception:
            # Paid for and lost, so it is counted; the first fault is the one to report.
            with suppress(Exception):
                await keep_unrated(
                    sessionmaker, person_id, posting.id, "not-recorded", posting_waits=False
                )
            raise
        if not recorded:
            continue
        if scored is None:
            tally.unreadable += 1
        else:
            tally.rated += 1
        if tally.rated + tally.unreadable == 1:  # the key answers again
            await keep_scoring_stop(sessionmaker, person_id, found.key, None)
        if tally.rated == 0 and tally.unreadable == FIRST_REPLIES:
            raise _Stopped("unusable-replies")


async def _is_gone(sessionmaker: async_sessionmaker[AsyncSession], person_id: int) -> bool:
    """False as well when the database will not say: what ended the batch is then reported."""
    try:
        async with sessionmaker() as session:
            return await person_is_gone(session, person_id)
    except Exception:
        return False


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
    """Run this person's batch, and log how it went.

    ``time_left`` gives the seconds until the caller is cut off; without it
    nothing cuts the batch off.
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
    except Exception as error:
        result = tally.result(person_id, "stopped", f"unexpected: {type(error).__name__}")
    else:
        result = tally.result(person_id, "finished")
    if result.end != "finished" and await _is_gone(sessionmaker, person_id):
        # A deletion is not a failure. It shows first as a rating the database will not take, or
        # as a key no longer saved.
        result = replace(result, end="person gone", reason=None)
    return _logged(result)


async def score_everyone(
    engine: AsyncEngine,
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    service_key: bytes,
    model_factory: ModelFactory | None,
) -> list[BatchResult]:
    async with sessionmaker() as session:
        people = await eligible_people(session)
    return [
        await score_person(
            engine, sessionmaker, person, service_key=service_key, model_factory=model_factory
        )
        for person in people
    ]
