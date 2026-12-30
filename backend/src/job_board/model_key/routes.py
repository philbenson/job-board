"""``/model-key``: read, save and remove the signed-in person's own model key.

Invariant: the key leaves the service only toward its provider. It arrives as
a secret, goes to the checker and into the seal, and nothing answered or logged
here carries it: a saved key shows only its last four characters.

Invariant: no database transaction or connection is held while the provider
is asked, so a slow check never ties up the pool. The session's work up to the
check is committed first.

Nothing is written unless the check accepts the key; a refused key leaves an
earlier one in place.

Invariant: a person has one key at a time, whichever provider it is of, and
Remove leaves them none. So Remove is refused while a key of theirs is being
checked, which would be written after it. A page can go on showing a key that
another page has replaced, so Remove can name the key it is for, by when that key
was checked, and leaves any other in place. A saved key takes the earlier one's
place in one statement, so there is no moment with neither, and of two saved at
the same instant the later one stays. All of it holds for a key of a provider this
build does not name, which another build may have saved: left there, that build
would go on spending on a key its owner had replaced or removed.
"""

from datetime import datetime, timedelta
from functools import partial
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, SecretStr
from sqlalchemy import delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.database import get_session
from job_board.model_key.check import KeyChecker, check_key, get_key_checker
from job_board.model_key.check_limits import CHECKS_PER_HOUR, CheckLimits
from job_board.model_key.failure import KeyFailure
from job_board.model_key.saved_key import of_a_provider_known_here
from job_board.model_key.sealing import seal, sealed_with
from job_board.models import ModelKey, Person
from job_board.providers.named import provider_named
from job_board.providers.provider import Provider
from job_board.settings import Settings
from job_board.table_codes import ProviderCode, ScoringStop
from job_board.web.signed_in_person import SIGN_IN_REQUIRED, Refused, current_person, get_settings
from job_board.web.wait_in_words import in_words

RefusalReason = Literal[
    "malformed",
    "rejected",
    "not-permitted",
    "model-not-found",
    "country-refused",
    "unavailable",
    "check-running",
    "too-many-checks",
]

# The wait is a little more than CHECK_CEILING_SECONDS in check.py.
CHECK_STILL_RUNNING = (
    "A check of a key of yours is still running, so nothing was removed. "
    "Wait half a minute, then press Remove again."
)
ANOTHER_SAVED_SINCE = (
    "Another key has been saved since. Look at which one is saved now before you remove it."
)

LONGEST_KEY = 512
# Well above four, so that showing a saved key's last four characters never shows
# most of it, whatever a provider accepts.
SHORTEST_KEY = 20
# An HTTP header carries only printable ASCII, and the key travels in one.
KEY_CHARACTERS = frozenset(chr(code) for code in range(0x21, 0x7F))

router = APIRouter()


class ModelKeyToSave(BaseModel):
    provider: ProviderCode
    key: SecretStr


class SavedModelKey(BaseModel):
    provider: ProviderCode
    last_four: str
    checked_at: datetime
    # False when the key was sealed under a service key this service no longer
    # holds, so it cannot be opened and the person must enter it again.
    usable: bool
    # Set when a request on the key found that it cannot be used; saving a key clears it.
    failure: KeyFailure | None
    failed_at: datetime | None
    # Why a batch of scoring last stopped on a key that still works. The next one asks
    # again, and its first reply clears this, as saving a key does.
    scoring_stopped: ScoringStop | None
    scoring_stopped_at: datetime | None


class ModelKeyRefused(BaseModel):
    detail: str
    reason: RefusalReason


def get_check_limits(request: Request) -> CheckLimits:
    limits: CheckLimits = request.app.state.check_limits
    return limits


def _refusals(provider: Provider) -> dict[RefusalReason, tuple[int, str]]:
    not_permitted = f"That key cannot use {provider.model}, the model this app runs."
    if provider.not_permitted_advice:
        not_permitted += f" {provider.not_permitted_advice}"
    return {
        "malformed": (
            422,
            f"That does not look like {provider.api_key_words}. Copy the whole key again, with no "
            f"spaces, and check that {provider.name} is the one chosen.",
        ),
        # A provider refuses another's key as it does a bad one of its own, so this asks.
        "rejected": (
            422,
            f"{provider.name} did not accept that key. Is {provider.name} the company that made "
            "it? If not, choose the company that did, and save the key again.",
        ),
        "not-permitted": (422, not_permitted),
        # Answered alike for a key that may not see the model and for a model that is gone.
        "model-not-found": (
            422,
            f"{provider.name} did not find {provider.model}, the model this app runs, for that "
            f"key. Either the key may not use it, or {provider.name} no longer offers it. If a "
            "second key says the same, it is the service that must change: tell whoever runs it.",
        ),
        "country-refused": (
            503,
            f"{provider.name} does not serve the place this service asks from, so nothing was "
            "saved. Your key is not the cause, and waiting will not help: tell whoever runs this "
            "service.",
        ),
        "unavailable": (
            503,
            f"{provider.name} did not confirm the key, so nothing was saved. Try again later; "
            f"if it keeps happening, check the key's limits in {provider.console}.",
        ),
        "check-running": (
            429,
            "A check of your key is already running. Wait for it to finish.",
        ),
        "too-many-checks": (
            429,
            f"You have checked a key {CHECKS_PER_HOUR} times in the last hour, the most allowed. "
            "You can check the next in",  # the wait is named after it
        ),
    }


def refused(
    reason: RefusalReason, provider: Provider, *, wait: timedelta | None = None
) -> JSONResponse:
    status_code, detail = _refusals(provider)[reason]
    if wait is not None:
        detail = f"{detail} {in_words(wait)}."
    body = ModelKeyRefused(detail=detail, reason=reason)
    return JSONResponse(status_code=status_code, content=body.model_dump())


def well_formed(key: str) -> bool:
    return SHORTEST_KEY <= len(key) <= LONGEST_KEY and set(key) <= KEY_CHARACTERS


def saved(row: ModelKey, settings: Settings) -> SavedModelKey:
    service_key = settings.model_key_encryption_key.get_secret_value()
    return SavedModelKey(
        provider=cast(ProviderCode, row.provider),  # as the table and the lookup both hold it
        last_four=row.last_four,
        checked_at=row.checked_at,
        usable=sealed_with(row.sealed_key, service_key=service_key),
        failure=cast(KeyFailure | None, row.failure),  # the table's check holds it to these
        failed_at=row.failed_at,
        scoring_stopped=cast(ScoringStop | None, row.scoring_stopped),  # held to these too
        scoring_stopped_at=row.scoring_stopped_at,
    )


@router.get(
    "/model-key",
    responses={
        **SIGN_IN_REQUIRED,
        404: {"model": Refused, "description": "No key saved"},
    },
)
async def read_model_key(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SavedModelKey:
    row = await session.scalar(
        select(ModelKey).where(ModelKey.person_id == person.id, of_a_provider_known_here())
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no model key saved")
    return saved(row, settings)


# The declared 422 replaces FastAPI's validation 422 in the API description. A
# body FastAPI cannot read at all, such as one missing a field, still gets its
# list-shaped 422, from the app's one validation answer, which never quotes it.
@router.put(
    "/model-key",
    response_model=SavedModelKey,  # a refusal is returned as its own response
    responses={
        **SIGN_IN_REQUIRED,
        422: {
            "model": ModelKeyRefused,
            "description": "A malformed key, or one the provider refused",
        },
        429: {"model": ModelKeyRefused, "description": "Too many checks of this person's keys"},
        503: {
            "model": ModelKeyRefused,
            "description": "The provider did not confirm the key, or serves nobody from here",
        },
    },
)
async def save_model_key(
    to_save: ModelKeyToSave,
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    check: Annotated[KeyChecker | None, Depends(get_key_checker)],
    limits: Annotated[CheckLimits, Depends(get_check_limits)],
) -> SavedModelKey | JSONResponse:
    provider = provider_named(to_save.provider)
    key = to_save.key.get_secret_value().strip()
    if not well_formed(key):
        return refused("malformed", provider)

    limited = limits.admit(person.clerk_user_id)
    if limited == "too-many-checks":
        return refused(limited, provider, wait=limits.until_the_next(person.clerk_user_id))
    if limited is not None:
        return refused(limited, provider)
    try:
        await session.commit()  # hold nothing open while the provider answers
        outcome = await (check or partial(check_key, provider))(key)
        if outcome != "accepted":
            return refused(outcome, provider)
        row = await _written(key, to_save.provider, person.id, session, settings)
        return saved(row, settings)
    finally:
        # Not before the key is written: a key sent later could be written first, and this
        # one, though older, would then take its place.
        limits.done(person.clerk_user_id)


async def _written(
    key: str, code: ProviderCode, person_id: int, session: AsyncSession, settings: Settings
) -> ModelKey:
    """Keep this key, sealed, as the person's one key, in place of any other."""
    sealed = seal(
        key,
        person_id,
        code,
        service_key=settings.model_key_encryption_key.get_secret_value(),
    )
    upsert = insert(ModelKey).values(
        person_id=person_id,
        provider=code,
        sealed_key=sealed,
        last_four=key[-4:],
        checked_at=func.now(),
    )
    upserted = await session.scalars(
        upsert.on_conflict_do_update(
            index_elements=[ModelKey.person_id],
            set_={
                "provider": upsert.excluded.provider,
                "sealed_key": upsert.excluded.sealed_key,
                "last_four": upsert.excluded.last_four,
                "checked_at": upsert.excluded.checked_at,
                "failure": None,
                "failed_at": None,
                "scoring_stopped": None,
                "scoring_stopped_at": None,
                "updated_at": func.now(),
            },
        ).returning(ModelKey)
    )
    row = upserted.one()  # an upsert always returns its row
    await session.commit()
    return row


@router.delete(
    "/model-key",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **SIGN_IN_REQUIRED,
        409: {
            "model": Refused,
            "description": "A key of this person's is being checked, or the key saved is not "
            "the one named",
        },
    },
)
async def remove_model_key(
    person: Annotated[Person, Depends(current_person)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limits: Annotated[CheckLimits, Depends(get_check_limits)],
    checked_at: Annotated[
        AwareDatetime | None,
        Query(
            description="When the key the person was shown was checked, as the key says it. One "
            "saved since is then left as it is. Without it, whichever key is there is removed."
        ),
    ] = None,
) -> Response:
    if limits.running(person.clerk_user_id):
        raise HTTPException(status.HTTP_409_CONFLICT, CHECK_STILL_RUNNING)
    theirs = ModelKey.person_id == person.id
    removal = delete(ModelKey).where(theirs)
    if checked_at is not None:
        # Compared by the database, which keeps the time whole and in no zone.
        removal = removal.where(ModelKey.checked_at == checked_at)
    removed = await session.scalar(removal.returning(ModelKey.id))
    if (
        checked_at is not None
        and removed is None
        and await session.scalar(select(exists().where(theirs)))
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, ANOTHER_SAVED_SINCE)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
