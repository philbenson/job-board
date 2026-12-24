"""The form a brief is asked for in, and what is read of a reply in it.

The schema a provider is sent holds no bounds, since each takes only a part of JSON
schema. The rules here hold the reply to them instead, as those of a rating do: the
person has paid for the whole of it, so a line that breaks a rule leaves its list
alone, and a reply is no brief only when it says nothing of the job.

The fits that broke one are counted, because the page says how many it does not show. A
fit given twice, or past the most asked for, is left out too and is not in that count:
nothing was wrong with it.

What a fit says was copied is not checked here (see ``job_board.briefs.brief``).
"""

import json
from collections.abc import Callable
from typing import Any, NamedTuple

from langchain_core.exceptions import ModelRefusalError
from langchain_core.messages import AIMessage
from pydantic import BaseModel, Field, field_validator, model_validator

from job_board.interview.failures import EmptyReply, ModelDeclined, ReplyCutOff
from job_board.model_words import keepable
from job_board.providers.provider import Provider

MAX_SENTENCES = 5  # on the job itself: what the work is, not the posting over again
MAX_FITS = 8  # as many as a person can speak to in one interview
MAX_GAPS = 8
MAX_QUESTIONS = 8  # more than there is ever time to ask, so there are some to choose from
MAX_NOT_SAID = 6
# Twice what is asked for: a line somewhat over was paid for and still reads as one.
ASKED_LINE_LENGTH = 200
MAX_LINE_LENGTH = 2 * ASKED_LINE_LENGTH


class Fit(BaseModel):
    """Something the posting asks for that the person has."""

    asked: str = Field(description="What the posting asks for.")
    have: str = Field(description="What the person has that meets it.")
    words: str = Field(
        description="The words it rests on, of the resume or of the skills in the profile, "
        "copied exactly."
    )


class Gap(BaseModel):
    """Something the posting asks for that neither the resume nor the profile shows."""

    asked: str = Field(description="What the posting asks for.")
    say: str = Field(description="One honest sentence on how the person can speak of it.")


def _line(text: object) -> str | None:
    """The text as one line that can be kept and shown, or None when it is not one."""
    if not isinstance(text, str):
        return None
    line = " ".join(keepable(text).split())
    return line if line and len(line) <= MAX_LINE_LENGTH else None


def _parts(form: type[BaseModel]) -> Callable[[object], dict[str, str] | None]:
    """Reads a line of several parts, or gives None for one that lacks any of them."""

    def read(item: object) -> dict[str, str] | None:
        if not isinstance(item, dict):
            return None
        parts = {name: _line(item.get(name)) for name in form.model_fields}
        whole = {name: part for name, part in parts.items() if part is not None}
        return whole if len(whole) == len(parts) else None

    return read


_fit = _parts(Fit)

# How each list's lines are read, and the most it keeps.
_LISTS: dict[str, tuple[Callable[[object], object | None], int]] = {
    "job": (_line, MAX_SENTENCES),
    "fits": (_fit, MAX_FITS),
    "gaps": (_parts(Gap), MAX_GAPS),
    "questions": (_line, MAX_QUESTIONS),
    "not_said": (_line, MAX_NOT_SAID),
}


class Draft(BaseModel):
    """A brief about one job, for the person who may apply for it."""

    job: list[str] = Field(
        description=f"What the work is, from the posting: up to {MAX_SENTENCES} plain sentences."
    )
    fits: list[Fit] = Field(
        description=f"Where the person fits what the posting asks for: up to {MAX_FITS}."
    )
    gaps: list[Gap] = Field(
        description="What the posting asks for that neither the resume nor the profile shows: "
        f"up to {MAX_GAPS}."
    )
    questions: list[str] = Field(
        description=f"What the person could ask the company: up to {MAX_QUESTIONS} questions."
    )
    not_said: list[str] = Field(
        description="What the posting leaves out that this person's profile cares about: up to "
        f"{MAX_NOT_SAID}."
    )

    @model_validator(mode="before")
    @classmethod
    def _the_lines_that_keep_the_rules(cls, reply: object) -> object:
        if not isinstance(reply, dict):
            return reply
        kept: dict[str, list[object]] = {}
        for name, (read, most) in _LISTS.items():
            lines: list[object] = []
            sent = reply.get(name)
            for item in sent if isinstance(sent, list) else []:
                line = read(item)
                if line is not None and line not in lines:
                    lines.append(line)
            kept[name] = lines[:most]
        return kept

    @field_validator("job")
    @classmethod
    def _something_on_the_job(cls, job: list[str]) -> list[str]:
        if not job:
            raise ValueError("nothing is said of the job")
        return job


class ReadDraft(NamedTuple):
    """What was read of a reply."""

    draft: Draft
    unusable_fits: int  # entries of its fits that were too long or lacked a part


def _unusable_fits(sent: object) -> int:
    return sum(_fit(item) is None for item in sent) if isinstance(sent, list) else 0


def draft_in(provider: Provider, answer: dict[str, Any]) -> ReadDraft:
    """The draft in a reply, or the reason there is none, raised.

    Read from the reply's own text, whole: the client's parser mends JSON that ended
    early, and would give half a brief for a whole one. What is raised never quotes it.
    """
    reply: AIMessage = answer["raw"]
    ending = provider.ending(reply)
    if ending == "declined" or isinstance(answer["parsing_error"], ModelRefusalError):
        raise ModelDeclined
    if ending == "cut-off":
        raise ReplyCutOff
    try:
        # By Python's own reader: pydantic's refuses a whole reply for half a surrogate pair.
        sent = json.loads(reply.text)
        draft = Draft.model_validate(sent)
    except ValueError:  # neither JSON nor, as pydantic says it, a brief
        raise EmptyReply from None
    return ReadDraft(draft, _unusable_fits(sent.get("fits")))
