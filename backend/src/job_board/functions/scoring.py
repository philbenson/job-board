"""The scoring function: one queued person's batch.

A failed run leaves its message in the queue, whose own settings say when it is
delivered again and after how many tries it is set aside, so a run fails only
for what an operator must see. What the next dispatch will try again anyway
ends well: above all a limit the person's key has just reached. A lost
connection to the model's provider is both. Midway through a batch it is a
passing fault and ends well; before the provider has answered about any posting
it may be that no run can reach it, which nothing else would tell the operator,
so it fails.
A person whose data was deleted, before their message came or while it was
worked on, ends the run well whatever else went wrong.

A person may have several messages at once, since dispatch does not know what is
already queued. No posting is recorded twice for it: a message that finds the
person's lock held ends well and rates nothing, and a later one rates only
postings that still have no score, up to one batch of them. While a person's
runs fail, though, each of their messages fails and is set aside on its own,
and a run that fails after the model's reply, before the rating is recorded,
has paid for that one posting, which a later run pays for again.
"""

import asyncio
import logging
from typing import Protocol

from pydantic import BaseModel, ConfigDict, PositiveInt, ValidationError
from sqlalchemy import URL, BigInteger, any_, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import make_sessionmaker
from job_board.functions.database import one_runs_engine
from job_board.functions.function_settings import database_address_and_service_key
from job_board.functions.start import RunFailed, failing_by_kind, start
from job_board.model_key.saved_key import of_a_provider_known_here
from job_board.model_key.sealing import sealed_with
from job_board.models import ModelKey
from job_board.scoring.batch import NOT_SEALED_HERE, BatchResult, score_person
from job_board.scoring.model import ModelFactory
from job_board.scoring.people import eligible_people

# The reasons a batch stops that are the person's own key's or that pass by
# themselves. Any other, one added later included, fails the run, but for a lost
# connection, which ``_fails_the_run`` judges by how far the batch had got.
#
# ``billing-or-country`` is left out on purpose. It may be the person's own
# billing, or a country Google does not serve, which is judged by where this
# function runs and is the operator's (``_BILLING_OR_COUNTRY`` in
# providers/google.py). Google's message tells the second apart only while it is
# worded as people have reported it, so this fails the run as ``country-refused``
# does, and the operator hears of it.
#
# ``unreadable-reply`` is left out too. Each one may have been paid for, and a client
# that cannot read its provider's replies would go on to the next posting at every dispatch.
# So is ``unusable-replies``, whose postings are lost until the operator mends it.
LEFT_FOR_THE_NEXT_DISPATCH = frozenset(
    {
        "rejected",
        "not-permitted",
        "no-credit",
        "spend-limit",
        "rate-limited",
        "server-error",
        "timed-out",
    }
)

log = logging.getLogger(__name__)


class Context(Protocol):
    """The part of Lambda's context object this function uses."""

    def get_remaining_time_in_millis(self) -> int: ...


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class _Message(_Strict):
    person_id: PositiveInt


class _Record(BaseModel):
    body: str


class _Event(BaseModel):
    Records: tuple[_Record]


def _person(event: object) -> int:
    """The person the event's one message names; anything else is refused unquoted."""
    try:
        [record] = _Event.model_validate(event).Records
        return _Message.model_validate_json(record.body).person_id
    except ValidationError:
        raise RunFailed(
            'malformed message: expected one record whose body is {"person_id": <positive integer>}'
        ) from None


def _fails_the_run(result: BatchResult) -> bool:
    if result.reason == "connection-error":
        return result.rated + result.unreadable + result.refused == 0
    return result.failed and result.reason not in LEFT_FOR_THE_NEXT_DISPATCH


async def _any_key_is_sealed_here(session: AsyncSession, service_key: bytes) -> bool:
    eligible = await eligible_people(session)
    sealed_keys = await session.scalars(
        select(ModelKey.sealed_key).where(
            ModelKey.person_id == any_(literal(eligible, ARRAY(BigInteger))),
            of_a_provider_known_here(),
        )
    )
    return any(sealed_with(sealed, service_key=service_key) for sealed in sealed_keys)


async def _score(
    address: URL,
    person: int,
    service_key: bytes,
    model_factory: ModelFactory | None,
    context: Context,
) -> tuple[BatchResult, bool]:
    """The batch's result, and whether its key is sealed under a service key nobody's is here."""
    async with one_runs_engine(address) as engine:
        sessionmaker = make_sessionmaker(engine)
        result = await score_person(
            engine,
            sessionmaker,
            person,
            service_key=service_key,
            model_factory=model_factory,
            time_left=lambda: context.get_remaining_time_in_millis() / 1000,
        )
        if not result.sealed_elsewhere:
            return result, False
        async with sessionmaker() as session:
            return result, not await _any_key_is_sealed_here(session, service_key)


def handler(event: object, context: Context, model_factory: ModelFactory | None = None) -> None:
    """Score one person once. ``model_factory`` is for the tests; Lambda passes the other two."""
    with failing_by_kind():
        start()
        person = _person(event)
        address, service_key = database_address_and_service_key()
        result, no_key_opens = asyncio.run(
            _score(address, person, service_key, model_factory, context)
        )
        if no_key_opens:
            raise RunFailed(
                f"person {person}: {NOT_SEALED_HERE}, and neither is anyone's: "
                "does MODEL_KEY_ENCRYPTION_KEY_PARAMETER name the service's own key?"
            )
        if _fails_the_run(result):
            raise RunFailed(f"person {person}: {result.reason}")
