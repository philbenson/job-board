"""What a person can keep beside a job, and the rules of each part of it.

One model takes what is written and reads back what is stored, in the table's columns and in the
JSON of three of them. So a rule that is tightened, or a new field of a group without a default,
needs the stored notes migrated first.

Invariant: null alone says that nothing is kept. A blank text, an empty list and a form of which
nothing is said all become it.
"""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from job_board.postings.posting_text import MAX_FIELD_CHARACTERS
from job_board.profiles.sections import DAYS_ON_SITE, MAX_PAY_USD
from job_board.text.days import day_up_to_today
from job_board.text.length_limits import LONGEST_TAKEN, Published, list_up_to, text_up_to
from job_board.text.long_text import checked_writing
from job_board.text.short_text import checked_text, fold, none_if_blank, sent_limit
from job_board.text.web_address import WebAddress

# The limits are judgements: each is past what a real note needs.
MAX_NOTE_LENGTH = 10_000
MAX_WEIGHING_LENGTH = 500
MAX_TECHNOLOGIES_LENGTH = 500
MAX_AGENCY_LENGTH = MAX_FIELD_CHARACTERS
MAX_QUESTIONS = 50
MAX_QUESTION_LENGTH = 1_000
MAX_FURTHER_LINKS = 10
MAX_NAME_LENGTH = MAX_FIELD_CHARACTERS
MAX_COUNT = 100_000_000  # more ratings, or answers, than anything has


def _unless_blank(check: Callable[[str], str], longest: int) -> Published:
    return Published(none_if_blank(check), LONGEST_TAKEN, longest)


def _unless_empty[Item](items: list[Item]) -> list[Item] | None:
    return items or None


Dollars = Annotated[int, Field(ge=1, le=MAX_PAY_USD)]
Count = Annotated[int, Field(ge=0, le=MAX_COUNT)]
Name = Annotated[str, text_up_to("a name", MAX_NAME_LENGTH)]
Question = Annotated[
    str,
    Published(
        checked_writing("a question", MAX_QUESTION_LENGTH), LONGEST_TAKEN, MAX_QUESTION_LENGTH
    ),
]


class _Kept(BaseModel):
    """Every field is there, null or not: a writer that does not know one is refused, where it
    would otherwise empty what it never showed.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    def says_something(self) -> bool:
        return any(said is not None for _, said in self)


class WorkplaceRating(_Kept):
    """How the people who work there rate the company, as some site gives it."""

    score: float = Field(ge=0, le=5, allow_inf_nan=False)
    given_by: Count | None = Field(description="How many people rated it.")
    whose: Name | None = Field(description="The site that gives the rating.")
    url: WebAddress | None


class ApplicationForm(_Kept):
    """What the person saw the application form ask for."""

    questions: (
        Annotated[
            list[Question],
            Field(max_length=sent_limit(MAX_QUESTIONS)),
            list_up_to("questions", MAX_QUESTIONS, fold),
            AfterValidator(_unless_empty),
        ]
        | None
    ) = Field(description="The questions that want a written answer, in the form's words.")
    written_answers: Count | None
    long_answers: Count | None = Field(description="How many of the written answers are long.")
    # Not strict, since a day is a text in JSON.
    read_on: Annotated[date, Field(strict=False), AfterValidator(day_up_to_today())] | None

    @model_validator(mode="after")
    def _some_of_them_long(self) -> Self:
        if self.written_answers is not None and (self.long_answers or 0) > self.written_answers:
            raise PydanticCustomError(
                "more_long_answers", "There cannot be more long answers than answers"
            )
        return self


def _unless_it_says_nothing(form: ApplicationForm) -> ApplicationForm | None:
    return form if form.says_something() else None


class FurtherLink(_Kept):
    """Another page about the job, beside its posting."""

    name: Name
    url: WebAddress


def _address(link: FurtherLink) -> str:
    return link.url


class JobNote(_Kept):
    """What a person keeps beside a job: each part null when they keep none."""

    note: (
        Annotated[str, _unless_blank(checked_writing("a note", MAX_NOTE_LENGTH), MAX_NOTE_LENGTH)]
        | None
    )
    own_fit: Annotated[int, Field(ge=1, le=5)] | None = Field(
        description="How well the job fits them, on the scale of the score."
    )
    still_weighing: (
        Annotated[
            str, _unless_blank(checked_text("a reason", MAX_WEIGHING_LENGTH), MAX_WEIGHING_LENGTH)
        ]
        | None
    ) = Field(description="Why they are still weighing the job. Null when they are not.")
    pay_to_ask: Dollars | None = Field(
        description="What they mean to ask for: like all pay here, whole US dollars a year."
    )
    pay_asked: Dollars | None = Field(description="What they asked for in the end.")
    posted_pay_low: Dollars | None = Field(description="What they know of the job's own pay.")
    posted_pay_high: Dollars | None
    office_days: Annotated[int, Field(ge=1, le=DAYS_ON_SITE)] | None = Field(
        description="Days a week in the office."
    )
    must_move: bool | None = Field(description="Whether the job means moving house.")
    agency: (
        Annotated[
            str, _unless_blank(checked_text("an agency", MAX_AGENCY_LENGTH), MAX_AGENCY_LENGTH)
        ]
        | None
    ) = Field(description="The recruiting agency that the job came through.")
    technologies: (
        Annotated[
            str,
            _unless_blank(
                checked_text("a list of technologies", MAX_TECHNOLOGIES_LENGTH),
                MAX_TECHNOLOGIES_LENGTH,
            ),
        ]
        | None
    )
    workplace_rating: WorkplaceRating | None
    application_form: Annotated[ApplicationForm, AfterValidator(_unless_it_says_nothing)] | None
    further_links: (
        Annotated[
            list[FurtherLink],
            Field(max_length=sent_limit(MAX_FURTHER_LINKS)),
            list_up_to("links", MAX_FURTHER_LINKS, _address),
            AfterValidator(_unless_empty),
        ]
        | None
    )

    @model_validator(mode="after")
    def _low_end_first(self) -> Self:
        low, high = self.posted_pay_low, self.posted_pay_high
        if low is not None and high is not None and low > high:
            raise PydanticCustomError(
                "posted_pay_order",
                "The low end of the posted pay cannot be above the high end",
            )
        return self


NOTHING_KEPT = JobNote.model_validate(dict.fromkeys(JobNote.model_fields))
