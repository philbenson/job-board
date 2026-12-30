"""The file of labeled postings: its shape, its faults, and where it may be kept.

A posting holds what the postings table would, under the same names, whether the
person pasted its link, and their label. The columns a source can leave empty
and that say the most, the place and the description, must be there even when
they are null, so a name mistyped is a fault and never a posting rated without
its description.

The whole file is checked before anything is sent, and its faults are named
together, each with its posting's number, counted from 1. A rule over several
names is checked once each of them is right.

A real person's file holds their profile and what they think of real companies,
and this repository is public, so a file inside a copy of the repository is
refused unread. The one exception is the invented set the repository holds.
"""

from pathlib import Path
from typing import Annotated, Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    ValidationError,
    field_validator,
    model_validator,
)

from job_board.postings.head import PostingHead
from job_board.postings.reading import ChosenPosting
from job_board.profiles.profile import Profile
from job_board.profiles.sections import MAX_PAY_USD, TargetTitles
from job_board.scoring.model import MAX_SCORE, MIN_SCORE
from job_board.table_codes import Workplace
from job_board.title_filters.ruled_out_words import FilterWords

INVENTED = Path(__file__).with_name("invented.json")
_PACKAGE = Path("backend/src/job_board")  # what a copy of the repository holds, wherever it is
_RULE_PREFIX = "Value error, "  # what pydantic puts before a rule's own words

# For a text that was read and does not say. A name left out only means that nobody noted it.
STATES_NONE: Final = "none"
_A_RANGE = "a range"  # pydantic puts it in a fault's place, where no name of the file stands


class CannotStart(Exception):
    """A run that would send nothing, with every reason why not."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


class UnusableFile(CannotStart):
    """The file was not read, or breaks its rules."""


class _Strict(BaseModel):
    # A label written as text is a fault, not a guess at what was meant.
    model_config = ConfigDict(strict=True, frozen=True)


type Dollars = Annotated[int, Field(ge=1, le=MAX_PAY_USD)]


class StatedPay(_Strict):
    """The yearly base pay a posting states, in whole US dollars; a single figure is both ends."""

    low: Dollars
    high: Dollars

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.low > self.high:
            raise ValueError("low must not be above high")
        return self


def _which_pay(value: object) -> str | None:
    """Which of the two a stated pay is meant as, so that only that one's faults are named."""
    if value == STATES_NONE:
        return STATES_NONE
    return _A_RANGE if isinstance(value, dict | StatedPay) else None


type StatedPayOrNone = Annotated[
    Annotated[StatedPay, Tag(_A_RANGE)] | Annotated[Literal["none"], Tag(STATES_NONE)],
    Discriminator(
        _which_pay,
        custom_error_type="neither",
        custom_error_message=(
            "must be a low and a high, or 'none' where the posting gives none in US dollars"
        ),
    ),
]


class LabeledPosting(_Strict):
    """One posting's columns, the person's label, and what it states, where that was noted."""

    title: str
    company_name: str | None = None
    board: str | None = None
    location: str | None
    workplace: Workplace | None = None
    pay_summary: str | None = None
    source_level: str | None = None
    content_html: str | None
    # True for a job the person added by its link, which is rated whatever its title and place.
    pasted: bool = False
    label: Annotated[int, Field(ge=MIN_SCORE, le=MAX_SCORE)]
    why: str | None = None
    # What a reader of the posting finds there, to hold the rating's own reading to.
    stated_workplace: Literal[Workplace, "none"] | None = None
    stated_pay: StatedPayOrNone | None = None

    @field_validator("title", "company_name", "board")
    @classmethod
    def _given(cls, name: str | None) -> str | None:
        if name is not None and not name.strip():
            raise ValueError("must not be empty")
        return name

    @model_validator(mode="after")
    def _somebody_is_hiring(self) -> Self:
        if self.company_name is None and self.board is None:
            raise ValueError("must have a company_name, or else the name of its board")
        return self

    @property
    def company(self) -> str:
        """As the postings table answers it: the board's name where the source gave no other."""
        return self.company_name or self.board or ""

    @property
    def company_is_the_board(self) -> bool:
        return self.company_name is None

    def as_chosen(self, number: int) -> ChosenPosting:
        """The row the service would read before it rates this posting."""
        return ChosenPosting(
            id=number,
            title=self.title,
            company=self.company,
            company_is_the_board=self.company_is_the_board,
            location=self.location,
            workplace=self.workplace,
            pay_summary=self.pay_summary,
            source_level=self.source_level,
            content_html=self.content_html,
        )

    def as_head(self, number: int) -> PostingHead:
        """What the service reads of it to decide whether it is rated at all."""
        return PostingHead(
            id=number,
            title=self.title,
            company=self.company,
            place=self.location,
            workplace=self.workplace,
        )


class LabeledSet(_Strict):
    """One person's profile, the words they ruled out of a title, and the postings they labeled."""

    about: str | None = None  # printed above the figures
    profile: Profile = Field(repr=False)
    filter_words: FilterWords | None = None
    postings: list[LabeledPosting] = Field(min_length=1, repr=False)

    @field_validator("profile")
    @classmethod
    def _somebody_the_service_rates_for(cls, profile: Profile) -> Profile:
        if not profile.target_titles:
            raise ValueError("must have a target title: nobody is rated for without one")
        # A profile read back from the database is trusted to have passed the check
        # of ``TargetTitles`` when it was saved. This one was typed by hand, so it
        # passes it here.
        try:
            titles = TargetTitles(titles=profile.target_titles).titles
        except ValidationError as error:
            faults = [
                _where(("target_titles", *each["loc"][1:])) + each["msg"].removeprefix(_RULE_PREFIX)
                for each in error.errors()
            ]
            raise ValueError("; ".join(faults)) from None
        return profile.model_copy(update={"target_titles": titles})

    @property
    def own_words(self) -> tuple[str, ...]:
        return tuple(self.filter_words.words) if self.filter_words else ()

    @property
    def numbered(self) -> list[tuple[int, LabeledPosting]]:
        """Each posting with its number, counted from 1, by which every line names it."""
        return list(enumerate(self.postings, 1))


def _where(place: tuple[int | str, ...]) -> str:
    """A fault's place as a person counts: "posting 3: label", "profile.target_titles.1"."""
    posting = ""
    if len(place) > 1 and place[0] == "postings" and isinstance(place[1], int):
        posting = f"posting {place[1] + 1}: "
        place = place[2:]
    named = ".".join(
        str(part + 1) if isinstance(part, int) else part for part in place if part != _A_RANGE
    )
    return posting + (f"{named}: " if named else "")


def _in_a_copy_of_the_repository(path: Path) -> bool:
    return any((folder / _PACKAGE).is_dir() for folder in path.parents)


def read_labeled_set(path: Path) -> LabeledSet:
    """The file at ``path``, whole and checked, or UnusableFile naming the faults found."""
    real = path.resolve()  # a link inside the repository or out of it is judged by its target
    if real != INVENTED.resolve() and _in_a_copy_of_the_repository(real):
        raise UnusableFile(
            [
                "the file is inside a copy of this public repository:"
                " keep it outside the repository, where it cannot be committed"
            ]
        )
    try:
        content = real.read_bytes()
    except OSError as error:
        raise UnusableFile([f"the file cannot be read: {type(error).__name__}"]) from None
    try:
        # A name nobody reads is a fault wherever it stands. Said here and not on the
        # models above, since the profile's own models are the service's.
        return LabeledSet.model_validate_json(content, extra="forbid")
    except ValidationError as error:
        raise UnusableFile(
            [
                _where(each["loc"]) + each["msg"].removeprefix(_RULE_PREFIX)
                for each in error.errors()
            ]
        ) from None
