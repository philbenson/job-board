"""The dispatch function: one queued message for each person who is ready to be scored.

Invariants:

- A message is ``{"person_id": <id>}`` and nothing else: nobody's words, no
  address and no key ever enter the queue.
- Every message is tried, and one that was not taken fails the run. So does a
  profile that could not be read, once the messages are sent: its person is not
  scored, and nothing else tells the operator.
- A person is queued while ``job_board.postings.duplicates.still_to_be_rated``
  has a posting for them, unless their profile changed within
  ``job_board.scoring.people.SETTLED_AFTER``. What the batch then leaves out in
  plain code is not known here: the postings outside their search by title or by
  place, those their title filters drop, and an old copy of a job on a board
  nobody reads any more.
  Someone with nothing else left is queued every time, for a run that asks the
  model nothing, and so is someone at their daily limit, whose run still
  records the postings dropped.
- A person still waiting in the queue, or whose runs are failing, is queued
  again: nothing here looks at the queue. No posting is recorded twice for it,
  since one batch runs at a time under the person's lock and each rates only
  what has no score yet. A run that fails after the model's reply, before the
  rating is recorded, has paid for that one posting, and a later run pays again.
- Someone whose every posting left waits a day, after a refusal or a request
  that got no answer, is not queued until one of them has waited it.
- Nobody is queued until everybody has been asked about, one question for each,
  so a run that is stopped at its time limit has queued nobody.
"""

import asyncio
import json
import logging
from contextlib import closing
from dataclasses import dataclass
from itertools import batched

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import URL, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import make_sessionmaker
from job_board.functions.database import one_runs_engine
from job_board.functions.function_settings import database_address
from job_board.functions.parameters import AWS_LIMITS
from job_board.functions.start import RunFailed, failing_by_kind, setting, start
from job_board.postings.duplicates import still_to_be_rated
from job_board.scoring.people import SETTLED_AFTER, people_on_schedule
from job_board.text.number_with_noun import with_noun

MESSAGES_PER_REQUEST = 10  # the most SendMessageBatch takes

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Found:
    to_queue: list[int]
    held_back: int  # with postings left too, but a profile that changed lately
    unreadable: int


async def _with_postings_left(session: AsyncSession, people: list[int]) -> list[int]:
    return [
        person
        for person in people
        if await session.scalar(select(exists(select(still_to_be_rated(person)))))
    ]


async def _find(address: URL) -> _Found:
    async with one_runs_engine(address) as engine, make_sessionmaker(engine)() as session:
        people = await people_on_schedule(session)
        return _Found(
            to_queue=await _with_postings_left(session, people.ready),
            held_back=len(await _with_postings_left(session, people.changing)),
            unreadable=len(people.unreadable),
        )


def _send(people: list[int], queue_url: str) -> int:
    """Queue a message for each person, and give how many the queue did not take."""
    failed = 0
    with closing(boto3.client("sqs", config=AWS_LIMITS)) as queue:
        for batch in batched(people, MESSAGES_PER_REQUEST, strict=False):
            try:
                answer = queue.send_message_batch(
                    QueueUrl=queue_url,
                    Entries=[
                        {"Id": str(person), "MessageBody": json.dumps({"person_id": person})}
                        for person in batch
                    ],
                )
            except (ClientError, BotoCoreError) as error:
                log.error("%d messages not sent: %s", len(batch), _kind(error))
                failed += len(batch)
                continue
            for entry in answer.get("Failed", []):
                log.error("person %s: message not sent: %s", entry["Id"], entry["Code"])
                failed += 1
    return failed


def _kind(error: ClientError | BotoCoreError) -> str:
    if isinstance(error, ClientError):
        return error.response.get("Error", {}).get("Code", "refused")
    return type(error).__name__


def handler(event: object, context: object) -> None:
    """Dispatch once. The schedule's event says nothing this reads."""
    with failing_by_kind():
        start()
        queue_url = setting("SCORING_QUEUE_URL")
        found = asyncio.run(_find(database_address()))
        queued = len(found.to_queue)
        failed = _send(found.to_queue, queue_url)
        log.info(
            "%d people with postings left to rate, before their search and title filters; "
            "%d messages sent; "
            "%d more wait until their profile has gone %d minutes without a change",
            queued,
            queued - failed,
            found.held_back,
            SETTLED_AFTER.total_seconds() / 60,
        )
        wrong = []
        if failed:
            verb = "was" if failed == 1 else "were"
            wrong.append(f"{failed} of {with_noun(queued, 'message')} {verb} not sent")
        if found.unreadable:
            wrong.append(f"{with_noun(found.unreadable, 'profile')} could not be read")
        if wrong:
            raise RunFailed("; ".join(wrong))
