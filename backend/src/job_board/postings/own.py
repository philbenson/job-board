"""The jobs that a person added: postings that belong to them, which this module alone writes.

Invariant: a caller holds the person's row until its transaction ends (``person_row.take_turn``).
Two requests at once then cannot both add one job, or pass ``MOST_JOBS`` together, and nothing is
put on a job as it goes. Nothing here commits.

Invariant: no two of a person's jobs have the same words, by the rule that makes two postings one
job (``Posting.job_key``). The second is refused, and nothing of it is kept.

Invariant: nothing opens, logs or repeats an address that a person gave.

What a person has on a job stays with its number when its words are corrected, whatever the new
words are. What they have on a board's posting covers the job only while the words are the same.

``expires_at`` is never set: the fetcher closes whatever is past it, whoever's it is.
"""

from datetime import UTC, date, datetime, time
from html import escape, unescape
from typing import Annotated, Any
from uuid import uuid4

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import LeadMark, LeadStar, LeadWriting, Posting, Score
from job_board.postings.duplicates import job_key_of
from job_board.postings.posting_text import MAX_DESCRIPTION_TO_WRITE_FROM, MAX_FIELD_CHARACTERS
from job_board.table_codes import OWN, Workplace
from job_board.text.days import day_up_to_today
from job_board.text.length_limits import LONGEST_TAKEN, Published, text_up_to
from job_board.text.long_text import checked_writing
from job_board.text.short_text import none_if_blank
from job_board.text.web_address import WebAddress

MOST_JOBS = 2_000  # years of adding several a week, and a list of them that is still quick to read
# No model is sent more of a posting, so a longer text would lose its middle with nobody told.
MAX_DESCRIPTION_LENGTH = MAX_DESCRIPTION_TO_WRITE_FROM

# What keeps a posting from being deleted while a row of theirs is on it. Every other table that
# refers to the postings loses its rows with one, or only its number.
HOLD_A_JOB_BACK: tuple[type[LeadMark | LeadStar | LeadWriting], ...] = (
    LeadMark,
    LeadStar,
    LeadWriting,
)
# The columns that a model is sent when it rates a job.
_WHAT_A_RATING_READS = frozenset(
    {"title", "company_name", "location", "workplace", "pay_summary", "content_html"}
)

# None for a blank one: a job without a text is not rated, and one with a blank text would be, on
# the person's key.
_description_or_none = none_if_blank(checked_writing("a description", MAX_DESCRIPTION_LENGTH))

Title = Annotated[str, text_up_to("a title", MAX_FIELD_CHARACTERS)]
Company = Annotated[str, text_up_to("a company", MAX_FIELD_CHARACTERS)]
Day = Annotated[date, AfterValidator(day_up_to_today())]


class _Details(BaseModel):
    """What may be said of a job beside its title and company, by the names that a lead has."""

    model_config = ConfigDict(extra="forbid")

    location: Annotated[str, text_up_to("a place", MAX_FIELD_CHARACTERS)] | None = None
    workplace: Workplace | None = None
    url: WebAddress | None = Field(
        default=None, description="Where the job is on the web. The service never opens it."
    )
    description: (
        Annotated[str, Published(_description_or_none, LONGEST_TAKEN, MAX_DESCRIPTION_LENGTH)]
        | None
    ) = Field(
        default=None,
        description="The posting's text, as they pasted it. A job without one is never rated.",
    )
    pay_summary: Annotated[str, text_up_to("a line about pay", MAX_FIELD_CHARACTERS)] | None = (
        Field(default=None, description="The pay, in the posting's own words.")
    )
    published_on: Day | None = None
    closed_on: Day | None = Field(default=None, description="Null while it is open.")


class JobToAdd(_Details):
    title: Title
    company: Company
    found_on: Day | None = Field(
        default=None,
        description="The day they found it. Without it, the day it closed, or now if it is open.",
    )


# For what may be left out and may not be null. By a factory, since a plain default would be
# published as what the job gets when it is left out, and nothing reads this one.
_LEFT_OUT: Any = Field(default_factory=lambda: None)


class Correction(_Details):
    """What is left out stays as it was, and null takes a detail away."""

    title: Title = _LEFT_OUT
    company: Company = _LEFT_OUT
    found_on: Day = _LEFT_OUT


class OwnJob(BaseModel):
    """What names one of a person's own jobs to them."""

    posting_id: int
    title: str
    company: str


class OwnJobAsSaid(OwnJob):
    """Every field of one of a person's own jobs, as they gave it."""

    location: str | None
    workplace: Workplace | None
    url: str | None
    description: str | None
    pay_summary: str | None
    # Moments, as every other list has them: which day one is depends on where the person is.
    found_at: datetime
    published_at: datetime | None
    closed_at: datetime | None
    rated: bool = Field(
        description="Whether a model was asked to rate this very job, which it is asked once, "
        "whether or not its answer could be read."
    )


class SameWords(Exception):
    """The person has a job with these words already, so nothing was changed."""

    def __init__(self, first: OwnJob) -> None:
        super().__init__(first.posting_id)
        self.first = first


class TooManyJobs(Exception):
    """The person has ``MOST_JOBS``, so nothing was added."""


async def add(session: AsyncSession, person_id: int, job: JobToAdd) -> OwnJob:
    now = datetime.now(UTC)
    found = _moment(job.found_on or job.closed_on, now) or now
    added = Posting(
        **{
            "url": "",
            **_as_kept(job, now),
            "person_id": person_id,
            "source": OWN,
            "board": "",
            "external_id": str(uuid4()),  # so that two people can each add one job
            "first_seen_at": found,
            "last_seen_at": found,
        }
    )
    # A savepoint, which a refusal takes back, so that the caller's transaction can go on.
    async with session.begin_nested():
        session.add(added)
        await session.flush()
        await _refuse_the_same_words(session, person_id, added.id)
        theirs = select(func.count()).where(Posting.person_id == person_id)
        if (await session.execute(theirs)).scalar_one() > MOST_JOBS:
            raise TooManyJobs
    return _named(added.id, added.title, added.company_name)


async def correct(
    session: AsyncSession, person_id: int, posting_id: int, correction: Correction
) -> OwnJob | None:
    """None when it is no job of theirs."""
    job = await session.scalar(select(Posting).where(_theirs(person_id, posting_id)))
    if job is None:
        return None
    now = datetime.now(UTC)
    kept = _as_kept(correction, now)
    if any(getattr(job, name) != kept[name] for name in kept.keys() & _WHAT_A_RATING_READS):
        kept["source_updated_at"] = now  # so that the list says the rating is of other words
    async with session.begin_nested():
        for name, value in kept.items():
            setattr(job, name, value)
        await session.flush()
        await _refuse_the_same_words(session, person_id, posting_id)
    return _named(job.id, job.title, job.company_name)


async def is_a_job_of(session: AsyncSession, person_id: int, posting_id: int) -> bool:
    return bool(await session.scalar(select(exists().where(_theirs(person_id, posting_id)))))


async def as_said(session: AsyncSession, person_id: int, posting_id: int) -> OwnJobAsSaid | None:
    """None when it is no job of theirs."""
    rated = exists().where(Score.posting_id == Posting.id, Score.person_id == person_id)
    found = await session.execute(
        select(Posting, rated.correlate(Posting)).where(_theirs(person_id, posting_id))
    )
    row = found.one_or_none()
    if row is None:
        return None
    job, was_rated = row
    return OwnJobAsSaid(
        **_named(job.id, job.title, job.company_name).model_dump(),
        location=job.location,
        workplace=job.workplace,
        url=job.url or None,
        description=None if job.content_html is None else _as_pasted(job.content_html),
        pay_summary=job.pay_summary,
        found_at=job.first_seen_at,
        published_at=job.first_published_at,
        closed_at=job.closed_at,
        rated=was_rated,
    )


async def remove(session: AsyncSession, person_id: int, posting_id: int) -> None:
    """The job goes with all that is on it. What is on a board's posting of the job stays."""
    await _remove(session, _theirs(person_id, posting_id))


async def remove_all_of(session: AsyncSession, person_id: int) -> None:
    await _remove(session, Posting.person_id == person_id)


async def _remove(session: AsyncSession, which: ColumnElement[bool]) -> None:
    """Whoever holds a row on one of the jobs: only a fault could have put another person's there,
    and it must not keep the owner's data from being deleted.
    """
    locked = select(Posting.id).where(which).order_by(Posting.id).with_for_update()
    jobs = (await session.scalars(locked)).all()
    for table in HOLD_A_JOB_BACK:
        await session.execute(delete(table).where(table.posting_id.in_(jobs)))
    await session.execute(delete(Posting).where(Posting.id.in_(jobs)))


def _theirs(person_id: int, posting_id: int) -> ColumnElement[bool]:
    return (Posting.id == posting_id) & (Posting.person_id == person_id)


async def _refuse_the_same_words(session: AsyncSession, person_id: int, posting_id: int) -> None:
    first = (
        await session.execute(
            select(Posting.id, Posting.title, Posting.company_name)
            .where(
                Posting.person_id == person_id,
                Posting.job_key == job_key_of(person_id, posting_id),
                Posting.id != posting_id,
            )
            .order_by(Posting.id)
            .limit(1)
        )
    ).one_or_none()
    if first is not None:
        raise SameWords(_named(*first))


def _named(posting_id: int, title: str, company: str | None) -> OwnJob:
    assert company is not None, "a job of a person's own is never kept without its company"
    return OwnJob(posting_id=posting_id, title=title, company=company)


def _as_kept(said: JobToAdd | Correction, now: datetime) -> dict[str, Any]:
    """The columns that keep what was said, and none for what was left out."""
    kept: dict[str, Any] = {}
    for name, value in said.model_dump(exclude_unset=True).items():
        match name:
            case "company":
                kept["company_name"] = value
            case "url":
                kept["url"] = value or ""  # the column is never null
            case "description":
                kept["content_html"] = None if value is None else _as_html(value)
            case "published_on":
                kept["first_published_at"] = _moment(value, now)
            case "closed_on":
                kept["closed_at"] = _moment(value, now)
            case "found_on":
                kept["first_seen_at"] = kept["last_seen_at"] = _moment(value, now)
            case _:
                kept[name] = value
    return kept


def _as_html(text: str) -> str:
    """The text as the HTML that shows it, since that is what the column holds of every posting:
    a line of it that looks like a tag is then read as words.
    """
    return "<br>".join(escape(text, quote=False).split("\n"))


def _as_pasted(kept: str) -> str:
    """The opposite of ``_as_html``. A tag that was typed was kept as words, so each one here is a
    line break.
    """
    return unescape(kept.replace("<br>", "\n"))


def _moment(day: date | None, now: datetime) -> datetime | None:
    """Now for today, and for tomorrow, which it can be where the person is; else the day's noon.

    So no moment is still to come, and of two on one day the one that was said later is later.
    """
    if day is None:
        return None
    return now if day >= now.date() else datetime.combine(day, time(12), UTC)
