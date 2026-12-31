"""The tools a question is answered with, which read what is the person's and write nothing.

Invariant: a tool reads only what belongs to the person whose question it is. The person's
id comes from the run alone: no tool's schema has a field for it, and a call carrying one
is refused, as is any key a schema does not name. A lead that is not there and another
person's answer alike.

Invariant: no tool can change anything or reach the network. Each reads inside a transaction
the database holds to reading (``reading``), and none takes anything like a query.

Invariant: all a tool gives, a posting's text and a person's own words alike, goes to the
model as data between tags (``found_block``), and together no more of it than
``MAX_TEXT_READ`` characters.

A tool added here has to be added to the test of an obedient model too, in
``tests/questions/test_question_runs.py``. The schemas are built once, so every request carries
the same tool list.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import ToolCall, ToolMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import ColumnElement, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_board.job_notes.keeping import note_on_job
from job_board.leads.listing import (
    QUICK_APPLY,
    Lead,
    ListedLead,
    is_starred,
    lead_now,
    leads_found,
)
from job_board.leads.rank import STATED_PAY
from job_board.leads.search_request import LeadFilters, LeadSearch
from job_board.marks.reading import Mark, marks_of
from job_board.model_runs.tool_calls import NO_SUCH_TOOL, call_id, input_schema, problems, refused
from job_board.models import LARGEST_BIGINT
from job_board.postings.reading import is_open, read_apart, text_to_rate, whole_postings
from job_board.profiles.profile import profile_of
from job_board.questions.answer import NamedLead, named_lead
from job_board.questions.given_note import given_note
from job_board.questions.limits import MAX_TEXT_READ
from job_board.questions.prompt import as_data, found_block, job_block
from job_board.table_codes import MarkKind
from job_board.text.addresses_left_out import given_words
from job_board.text.unseen_characters import as_seen

MOST_LISTED = 25  # far past what a short answer names
MAX_PAY = 10_000_000  # the most the table keeps of a posted pay

NO_MORE = (
    "No more can be read for this question. Answer it from what was read, and say what you "
    "could not look at if the answer needs it."
)
NO_SUCH_LEAD = "No lead of theirs has that id."
NOTE_LEFT_OUT = "They keep a note beside this job, too long to be given here."


class FindLeads(LeadFilters):
    """What ``find_leads`` takes."""

    pay_at_least: int | None = Field(
        default=None,
        ge=1,
        le=MAX_PAY,
        description=(
            "Only leads whose stated pay reaches this, in whole US dollars a year. The top of a "
            "range counts, so 60,000 to 80,000 reaches 70,000. Leads that state no pay are left "
            "out, and the answer's state_no_pay says how many of them match the rest."
        ),
    )
    starred: bool | None = Field(
        default=None, description="Only leads they starred, or only those they did not."
    )
    quick_apply: bool | None = Field(
        default=None,
        description=(
            "Only leads quick to apply to, whose form asks for at most one written answer and no "
            "long one, or only those known not to be. Many forms are unknown and are in neither."
        ),
    )


class ReadLead(BaseModel):
    """What ``read_lead`` takes."""

    model_config = ConfigDict(extra="forbid")

    lead_id: int = Field(ge=1, le=LARGEST_BIGINT, description="The lead's id, as a tool gave it.")


class FindMarked(BaseModel):
    """What ``find_marked`` takes."""

    model_config = ConfigDict(extra="forbid")

    kind: MarkKind = Field(description="The jobs they applied to, or the ones they passed on.")
    offset: int = Field(default=0, ge=0, le=LARGEST_BIGINT)


class ReadProfile(BaseModel):
    """What ``read_profile`` takes: nothing."""

    model_config = ConfigDict(extra="forbid")


def _written(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


@dataclass(frozen=True)
class _Found:
    """What a tool gives, of which only a part may still fit."""

    whole: dict[str, Any]
    named: list[NamedLead]  # the leads in it, which an answer may then name
    # The key of the list in ``whole`` that may be given in part, one item for each lead named.
    listed: str | None = None
    # What is given where a whole with no such list does not fit.
    instead: _Found | None = None

    def within(self, most: int) -> _Found | None:
        """The same with no more of its items than ``most`` characters hold, or None for none.

        Each item is measured alone and as it is sent, and only until one does not fit, so
        that a long list is not written out whole to learn how little of it does.
        """
        if self.listed is None:
            return self
        for index, item in enumerate(self.whole[self.listed]):
            most -= len(as_data(_written(item)))
            if most < 0:
                return self._first(index)
        return self

    def shorter(self) -> _Found | None:
        """The same with one item fewer, or what stands in for it, or None with neither."""
        return self.instead if self.listed is None else self._first(len(self.named) - 1)

    def _first(self, count: int) -> _Found | None:
        """The same with its first ``count`` items, saying how many they are, or None for none."""
        if self.listed is None or count < 1:
            return None
        items = self.whole[self.listed][:count]
        return _Found(
            {**self.whole, "given": count, self.listed: items}, self.named[:count], self.listed
        )


@asynccontextmanager
async def reading(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    """A session whose one transaction the database refuses any write in."""
    async with sessionmaker() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        yield session


def _day(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).date().isoformat()


def _said_of(lead: Lead) -> dict[str, Any]:
    # Named one by one. The lead that a mark keeps has what the person said on that day, so
    # their own fit is given beside this, as they say it now.
    return {
        "id": lead.posting_id,
        "title": as_seen(lead.title),
        "company": as_seen(lead.company),
        "location": as_seen(lead.location or "") or None,
        "workplace": lead.workplace,
        "published": _day(lead.published_at),
        "score": lead.score,
        "fit": lead.fit,
        "rating_reason": lead.reason,
        "posted_pay_low": lead.posted_pay_low,
        "posted_pay_high": lead.posted_pay_high,
        "pay_to_ask_for": lead.pay_ask,
    }


def _theirs(job: ListedLead | Mark) -> dict[str, Any]:
    """What a list gives of the note beside a job.

    Each only where they said it, so that a job with no note costs no more to send.
    """
    said: dict[str, Any] = {}
    if job.own_fit is not None:
        said["their_own_fit"] = job.own_fit
    if job.still_weighing is not None:
        said["still_weighing"] = given_words(job.still_weighing)
    return said


def _listed_lead(lead: ListedLead) -> dict[str, Any]:
    return {
        **_said_of(lead),
        **_theirs(lead),
        "closed": _day(lead.closed_at),
        "starred": lead.starred,
        "quick_apply": lead.quick_apply,
    }


async def _find_leads(session: AsyncSession, person_id: int, asked: FindLeads) -> _Found:
    search = LeadSearch(**asked.model_dump(include=set(LeadFilters.model_fields)))
    also: list[ColumnElement[bool]] = []
    if asked.starred is not None:
        also.append(is_starred(person_id).is_(asked.starred))
    if asked.quick_apply is not None:
        also.append(QUICK_APPLY.is_(asked.quick_apply))
    whole: dict[str, Any] = {}
    paid = also
    if asked.pay_at_least is not None:
        paid = [*also, asked.pay_at_least <= STATED_PAY]
        # These may pay as much and do not say, so the person should hear that they are there.
        # From the first on, since past the last of them the total takes a second query.
        first = search.model_copy(update={"offset": 0})
        silent = [*also, STATED_PAY.is_(None)]
        whole["state_no_pay"] = (
            await leads_found(session, person_id, first, also=silent, limit=1)
        ).total
    found = await leads_found(session, person_id, search, also=paid, limit=MOST_LISTED)
    leads = [_listed_lead(lead) for lead in found.leads]
    return _Found(
        {"total": found.total, "given": len(leads), **whole, "leads": leads},
        [named_lead(lead) for lead in found.leads],
        "leads",
    )


async def _lead_whole(session: AsyncSession, person_id: int, posting_id: int) -> _Found | None:
    lead = await lead_now(session, person_id, posting_id)
    posting = (await whole_postings(session, [posting_id])).get(posting_id)
    if lead is None or posting is None:  # they can remove a job of their own between the two
        return None
    whole = {
        **_said_of(lead),
        "still_open": await is_open(session, posting_id),
        "matches": lead.matches,
        "gaps": lead.gaps,
        "posting": await read_apart(text_to_rate, posting),
    }
    alone = _Found(whole, [named_lead(lead)])
    note = await note_on_job(session, person_id, posting_id)
    if note is None or not note.says_something():
        return alone
    return replace(
        alone,
        whole={**whole, "their_note": given_note(note)},
        instead=replace(alone, whole={**whole, "their_note": NOTE_LEFT_OUT}),
    )


async def _read_lead(session: AsyncSession, person_id: int, asked: ReadLead) -> _Found | None:
    return await _lead_whole(session, person_id, asked.lead_id)


def _marked_job(mark: Mark) -> dict[str, Any]:
    """The job as it stood when they marked it, and what they say of it."""
    return {
        **_said_of(mark.lead),
        **_theirs(mark),
        "still_open": mark.still_open,
        "marked": mark.happened_on.isoformat() if mark.happened_on else _day(mark.marked_at),
        "reason_for_passing": mark.reason and given_words(mark.reason),
        "updates": [
            {
                "on": update.happened_on.isoformat(),
                "stage": update.stage,
                "note": update.note and given_words(update.note),
            }
            for update in mark.updates
        ],
    }


async def _find_marked(session: AsyncSession, person_id: int, asked: FindMarked) -> _Found:
    found = await marks_of(session, person_id, asked.kind, offset=asked.offset, limit=MOST_LISTED)
    jobs = [_marked_job(mark) for mark in found.marks]
    return _Found(
        {"total": found.total, "given": len(jobs), "jobs": jobs},
        [named_lead(mark.lead) for mark in found.marks],
        "jobs",
    )


async def _read_profile(session: AsyncSession, person_id: int, asked: ReadProfile) -> _Found:
    return _Found((await profile_of(session, person_id)).model_dump(mode="json"), [])


@dataclass(frozen=True)
class _Tool:
    name: str
    description: str
    body: type[BaseModel]  # what the model may send, refusing every key it does not name
    read: Callable[[AsyncSession, int, Any], Awaitable[_Found | None]]

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": input_schema(self.body),
        }


_TOOLS = (
    _Tool(
        "find_leads",
        "Find the person's leads: open postings rated for them, and jobs that they added, which "
        "they have not applied to or passed on. It gives up to "
        f"{MOST_LISTED} at a time, starred ones first. Every filter given must hold, and none "
        "gives them all. With closed, it gives the ones that have closed instead, each with the "
        "day. Each lead comes with the fit they gave it and why they are still weighing it, where "
        "they said so. The answer has the total, and offset gives the ones after the first.",
        FindLeads,
        _find_leads,
    ),
    _Tool(
        "read_lead",
        "Read one lead or marked job of the person's, by its id: its rating if it has one, what "
        "matches, what is missing, whether it is still open, the posting's own text, and the note "
        "that they keep beside it, in their own words.",
        ReadLead,
        _read_lead,
    ),
    _Tool(
        "find_marked",
        "Find the jobs the person applied to, each with its dated updates, or the jobs they "
        f"passed on, each with the reason they gave: the latest first, up to {MOST_LISTED} at a "
        "time, with the total. Each is as it stood when they marked it, but for still_open, "
        "their_own_fit and still_weighing, which are as they are now.",
        FindMarked,
        _find_marked,
    ),
    _Tool(
        "read_profile",
        "Read the person's job-search profile: the titles, places, pay, skills, gaps, "
        "deal-breakers, companies and rules of their own that leads are rated against. Their "
        "resume is not in it.",
        ReadProfile,
        _read_profile,
    ),
)
_BY_NAME = {tool.name: tool for tool in _TOOLS}
TOOLS: tuple[dict[str, Any], ...] = tuple(tool.schema() for tool in _TOOLS)


class RunReading:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], person_id: int) -> None:
        self._sessionmaker = sessionmaker
        self._person_id = person_id
        self.left = MAX_TEXT_READ
        self.given: dict[int, NamedLead] = {}

    async def answer(self, call: ToolCall) -> ToolMessage:
        tool = _BY_NAME.get(call["name"])
        if tool is None:
            return refused(call, NO_SUCH_TOOL)
        try:
            asked = tool.body.model_validate(call["args"])
        except ValidationError as refusal:
            return refused(call, f"Refused: {problems(refusal)}")
        if self.left == 0:
            return refused(call, NO_MORE)
        async with reading(self._sessionmaker) as session:
            found = await tool.read(session, self._person_id, asked)
        if found is None:
            return refused(call, NO_SUCH_LEAD)
        block = self._give(found, found_block)
        if block is None:
            return refused(call, NO_MORE)
        return ToolMessage(block, tool_call_id=call_id(call), name=call["name"])

    async def job(self, posting_id: int) -> str | None:
        """The job a question is about, as its block, or None when it is no lead of theirs."""
        async with reading(self._sessionmaker) as session:
            found = await _lead_whole(session, self._person_id, posting_id)
        return None if found is None else self._give(found, job_block)

    def _give(self, found: _Found, as_block: Callable[[str], str]) -> str | None:
        """What of it fits in what is left to give, or None, after which nothing more is given."""
        part = found.within(self.left)
        # Again only when the text around the items takes it over, or for a job with a long note.
        while part is not None:
            block = as_block(_written(part.whole))
            if len(block) <= self.left:
                self.left -= len(block)
                self.given |= {lead.posting_id: lead for lead in part.named}
                return block
            part = part.shorter()
        self.left = 0  # the model is told that nothing more can be read
        return None
