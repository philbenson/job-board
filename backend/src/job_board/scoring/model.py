"""The rating a model gives one posting, and the model that gives it.

Invariant: the person's key goes only to its provider's API, as the request's
only credential (see ``job_board.providers``).
"""

import json
import unicodedata
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from functools import partial
from typing import Annotated, Any, Literal

from langchain_core.exceptions import ModelRefusalError, OutputParserException
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from job_board.profile_rules import DIRECTION_CONTROLS
from job_board.profile_sections import MAX_PAY_USD, Pay
from job_board.providers.provider import ChatLimits, Effort, Provider
from job_board.unseen_characters import without_hidden

MIN_SCORE = 1
MAX_SCORE = 5
MAX_REASON_LENGTH = 200  # one sentence, short enough to show beside a posting's title
MAX_FIT = 100
# How far a fit may stand from its score. The two are one judgement made on two
# scales, so past half the scale one of them is wrong, and the score is the one
# the rating rests on.
MAX_FIT_FROM_SCORE = MAX_FIT // 2
MAX_LINES = 5  # matches, and gaps: enough to judge a posting by without opening it
MAX_LINE_LENGTH = 120  # a few words naming one fact
MAX_OFFICE_DAYS = 5
# How many times what the person asks for a pay ask may be. The posted pay it is held under is
# in the same reply, which a posting's own words may lead, so this is the one limit on it that
# the posting has no say in. A better paid posting may still raise the ask well above theirs.
MOST_TIMES_THEIR_ASK = 3
# A rating is a small judgement, paid for from the person's own key, so a higher effort has to
# be shown to rate a measured set of postings better.
EFFORT: Effort = "low"
# What the model thinks counts toward the limit as well as what it writes. The limit leaves room
# for short thinking at that effort, and for the longest rating the rules below allow, some
# 1,700 characters, and still bounds what a runaway reply costs.
MAX_TOKENS = 5120
# A rating that runs past its timeout is passed over, or stops the person's
# batch, and records nothing, so the same posting would be asked for, and paid
# for, on every run.
# The timeout is therefore sized to let the whole token limit arrive, at the
# slowest its provider is taken to write: 5,120 tokens at 25 a second is about
# 205 seconds, and 30 more for reading the input makes about 235.


def reply_seconds(provider: Provider) -> float:
    """The longest one rating is waited for."""
    return provider.longest_reply(MAX_TOKENS)


# A model that takes the prompt's messages and answers a Rating, or raises.
type RatingModel = Runnable[LanguageModelInput, Any]
# Opens the model for one batch on that person's key. Only the tests give one: None
# in its place asks for the real model, ``rating_model``.
type ModelFactory = Callable[[str], AbstractAsyncContextManager[RatingModel]]


class RatingCutOff(Exception):
    """The reply stopped, mostly at the token limit, before it was a whole rating.

    It carries none of the reply, so it can be logged or raised anywhere.
    """


def _one_line(text: str, kind: str, longest: int) -> str:
    """The text trimmed, with nothing hidden in it, or a ValueError naming the rule it breaks."""
    # Looked for in the text as it came, since they are hidden too. They would reorder the
    # sentence where it is shown, as they would a target title.
    if not DIRECTION_CONTROLS.isdisjoint(text):
        raise ValueError(f"{kind} holds a text direction control")
    trimmed = without_hidden(text).strip()
    if not trimmed:
        raise ValueError(f"{kind} is empty")
    if len(trimmed) > longest:
        raise ValueError(f"{kind} is longer than {longest} characters")
    if len(trimmed.splitlines()) > 1:  # every line break Python knows, not only \n
        raise ValueError(f"{kind} runs over more than one line")
    # Controls (NUL among them, which PostgreSQL text cannot hold) and lone
    # surrogates would fail the insert.
    if any(unicodedata.category(character) in {"Cc", "Cs"} for character in trimmed):
        raise ValueError(f"{kind} holds a control character")
    return trimmed


def _every_field_required(schema: dict[str, Any]) -> None:
    # The model answers every field, with a null where it has nothing to say,
    # though a reply that lacks one is still read. A default has no place in a
    # schema whose every field is required.
    schema["required"] = list(schema["properties"])
    for field in schema["properties"].values():
        field.pop("default", None)


# Plain aliases, not type statements, which would put a reference in the schema.
Workplace = Literal["remote", "hybrid", "on-site"]
Dollars = Annotated[int, Field(ge=1, le=MAX_PAY_USD)]


class Rating(BaseModel):
    """How well one posting fits the person's profile, and why."""

    # The rules here are what hold a reply to its bounds: the schema sent to the model gives
    # most of them in the descriptions alone. Strict, so a score sent as text or as a fraction
    # is no score.
    #
    # The score and the reason are the rating: a reply that breaks a rule of
    # either is no rating. Everything after them is a detail, and the person
    # has paid for the rest: a detail that breaks its rule is left out alone,
    # as null, and a line that breaks one leaves its list.
    model_config = ConfigDict(strict=True, json_schema_extra=_every_field_required)

    score: int = Field(
        description=(
            f"How well the posting fits the person's profile: a whole number from {MIN_SCORE}, "
            f"a poor fit, to {MAX_SCORE}, a strong fit."
        )
    )
    reason: str = Field(
        description=(
            f"One plain sentence saying why, on one line, at most {MAX_REASON_LENGTH} characters."
        )
    )
    # Null only when the reply's fit breaks its rule or stands too far from the
    # score, so the model is asked for a number and never offered the null.
    fit: Annotated[
        Annotated[int, Field(ge=0, le=MAX_FIT)] | None, WithJsonSchema({"type": "integer"})
    ] = Field(
        default=None,
        description=(
            f"The same judgement on a finer scale: a whole number from 0 to {MAX_FIT}, where "
            f"{MAX_FIT} meets everything the profile asks for."
        ),
    )
    matches: list[str] = Field(
        default=[],
        description=(
            f"What the posting asks for that the person has: at most {MAX_LINES} lines, each one "
            f"fact of at most {MAX_LINE_LENGTH} characters."
        ),
    )
    gaps: list[str] = Field(
        default=[],
        description=(
            f"What the posting asks for that the person lacks: at most {MAX_LINES} lines, each "
            f"one fact of at most {MAX_LINE_LENGTH} characters."
        ),
    )
    pay_ask: Dollars | None = Field(
        default=None,
        description=(
            "The yearly base pay to ask for, in whole US dollars, or null when the profile gives "
            "no pay or the posting gives nothing to judge it by."
        ),
    )
    posted_pay_low: Dollars | None = Field(
        default=None,
        description=(
            "The bottom of the base pay the posting states, as whole US dollars a year, or null."
        ),
    )
    posted_pay_high: Dollars | None = Field(
        default=None,
        description=(
            "The top of the base pay the posting states, as whole US dollars a year, or null."
        ),
    )
    workplace: Workplace | None = Field(
        default=None,
        description="Where the posting says the work is done, or null when it does not say.",
    )
    office_days: Annotated[int, Field(ge=1, le=MAX_OFFICE_DAYS)] | None = Field(
        default=None,
        description=(
            f"Days a week in the office, from 1 to {MAX_OFFICE_DAYS}, or null when the posting "
            "gives no number."
        ),
    )

    @field_validator("score")
    @classmethod
    def _within_the_scale(cls, score: int) -> int:
        if not MIN_SCORE <= score <= MAX_SCORE:
            raise ValueError(f"the score must be from {MIN_SCORE} to {MAX_SCORE}")
        return score

    @field_validator("reason")
    @classmethod
    def _one_short_line(cls, reason: str) -> str:
        return _one_line(reason, "the reason", MAX_REASON_LENGTH)

    @field_validator("matches", "gaps", mode="before")
    @classmethod
    def _the_lines_that_keep_the_rules(cls, lines: object) -> list[str]:
        kept: list[str] = []
        for line in lines if isinstance(lines, list) else []:
            if not isinstance(line, str):
                continue
            try:
                checked = _one_line(line, "the line", MAX_LINE_LENGTH)
            except ValueError:
                continue
            if checked not in kept:
                kept.append(checked)
        return kept[:MAX_LINES]

    @field_validator("workplace", mode="before")
    @classmethod
    def _in_any_capitals(cls, workplace: object) -> object:
        # Structured output holds the model to the words, not to their capitals.
        return workplace.lower() if isinstance(workplace, str) else workplace

    @field_validator(
        "fit",
        "pay_ask",
        "posted_pay_low",
        "posted_pay_high",
        "workplace",
        "office_days",
        mode="wrap",
    )
    @classmethod
    def _null_when_it_breaks_its_rule(
        cls, value: object, check: ValidatorFunctionWrapHandler
    ) -> object:
        try:
            return check(value)
        except ValidationError:
            return None

    @model_validator(mode="after")
    def _posted_pay_in_order(self) -> Rating:
        low, high = self.posted_pay_low, self.posted_pay_high
        if low is not None and high is not None and low > high:
            # Nothing says which of the two is wrong.
            self.posted_pay_low = self.posted_pay_high = None
        return self

    @model_validator(mode="after")
    def _fit_near_the_score(self) -> Rating:
        stands_for = MAX_FIT * (self.score - MIN_SCORE) // (MAX_SCORE - MIN_SCORE)
        if self.fit is not None and abs(self.fit - stands_for) > MAX_FIT_FROM_SCORE:
            self.fit = None
        return self

    def ask_within(self, pay: Pay | None) -> int | None:
        """The pay ask, or None when the person could not use it.

        That is when they gave no pay to ask from, when it is below their floor
        or far above what they ask for, and when it is above both the top of the
        posted pay and their floor: the floor may still be asked for where the
        posting pays less than it. A person who asks for nothing gives no
        measure of what is far above.
        """
        if self.pay_ask is None or pay is None or self.pay_ask < pay.floor_usd:
            return None
        if pay.ask_usd > 0 and self.pay_ask > MOST_TIMES_THEIR_ASK * pay.ask_usd:
            return None
        top = self.posted_pay_high
        if top is not None and self.pay_ask > max(top, pay.floor_usd):
            return None
        return self.pay_ask


def _is_whole_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _one_rating(provider: Provider, answer: dict[str, Any]) -> Any:
    """The rating in a reply, or the reason there is none, raised.

    The parser mends unclosed JSON, so a reply that ended early inside its
    reason would read as a rating with half a sentence: a reply counts only when
    its text is whole JSON on its own, however it ended. Structured output makes
    a finished reply whole, so this costs nothing. One that is not whole raises
    RatingCutOff when it stopped early, and is unreadable otherwise. A
    refusal, which may hold part of a reply or none, is raised first, as it
    came. A reply that is whole but no rating raises the parser's own error as
    it came; it quotes the reply, so it is never logged.
    """
    raw: AIMessage = answer["raw"]
    error: BaseException | None = answer["parsing_error"]
    if isinstance(error, ModelRefusalError):
        raise error
    if not _is_whole_json(raw.text):
        if provider.ending(raw) == "cut-off":
            raise RatingCutOff
        raise OutputParserException("the reply is not whole JSON")
    if error is not None:
        raise error
    return answer["parsed"]


@asynccontextmanager
async def rating_model(
    provider: Provider,
    key: str,
    *,
    base_url: str | None = None,
    timeout_seconds: float | None = None,
) -> AsyncIterator[RatingModel]:
    """The provider's model on the person's own key, answering a Rating, for as long as it is used.

    No retries: the schedule is the retry, and a retried call costs the person
    twice. ``base_url`` and ``timeout_seconds`` are for the tests, which point it at a
    local server. The raw reply comes back beside the parsed one only so its
    text can be checked whole and a reply cut off told apart; what
    leaves this model is a Rating, or an exception.

    A scoring function's process runs batch after batch, each on an event loop of
    its own, so nothing connected in one may outlast it: the model is closed with
    the batch, and where LangChain keeps connections for the whole process each
    request closes its own.
    """
    limits = ChatLimits(
        max_tokens=MAX_TOKENS,
        effort=EFFORT,
        timeout_seconds=reply_seconds(provider) if timeout_seconds is None else timeout_seconds,
        closes_connection=True,
    )
    opened = provider.opened(key, limits, base_url)
    del key  # or an error raised while the model is used would carry it in this frame
    async with opened as chat:
        yield provider.answering(chat, Rating) | RunnableLambda(partial(_one_rating, provider))
