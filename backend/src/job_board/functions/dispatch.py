"""The dispatch function: one queued message for each person with postings to be scored.

Invariants:

- A message is ``{"person_id": <id>}`` and nothing else: nobody's words, no
  address and no key ever enter the queue.
- Every message is tried, and one that was not taken fails the run.
- A person still waiting in the queue, or whose runs are failing, is queued
  again: nothing here looks at the queue. No posting is recorded twice for it,
  since one batch runs at a time under the person's lock and each rates only
  what has no score yet. A run that fails after the model's reply, before the
  rating is recorded, has paid for that one posting, and a later run pays again.
"""

import asyncio
import json
import logging
from contextlib import closing
from itertools import batched

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import URL, BigInteger, any_, exists, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import make_sessionmaker
from job_board.functions.database import one_runs_engine
from job_board.functions.function_settings import database_address
from job_board.functions.parameters import AWS_LIMITS
from job_board.functions.start import RunFailed, failing_by_kind, setting, start
from job_board.models import Person, Posting, Score
from job_board.scoring.people import eligible_people

MESSAGES_PER_REQUEST = 10  # the most SendMessageBatch takes

log = logging.getLogger(__name__)


async def people_to_score(session: AsyncSession) -> list[int]:
    """Everyone to score who has at least one open posting without a score, in order of id."""
    eligible = await eligible_people(session)
    # Tied by name to the outer person: two levels down, SQLAlchemy would otherwise
    # list the people again, and anyone's score would count as everyone's.
    scored = (
        exists()
        .where(Score.person_id == Person.id, Score.posting_id == Posting.id)
        .correlate(Person, Posting)
    )
    waiting = exists().where(Posting.closed_at.is_(None), ~scored)
    rows = await session.scalars(
        select(Person.id)
        .where(Person.id == any_(literal(eligible, ARRAY(BigInteger))), waiting)
        .order_by(Person.id)
    )
    return list(rows)


async def _find(address: URL) -> list[int]:
    async with one_runs_engine(address) as engine, make_sessionmaker(engine)() as session:
        return await people_to_score(session)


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
        people = asyncio.run(_find(database_address()))
        failed = _send(people, queue_url)
        log.info("%d people to score, %d messages sent", len(people), len(people) - failed)
        if failed:
            raise RunFailed(f"{failed} of {len(people)} messages were not sent")
