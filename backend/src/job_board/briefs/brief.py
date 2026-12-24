"""A brief as it is kept and shown: a model's draft, once each fit was held to its own words.

Invariant: no fit is kept but one whose words are in the resume or in the lines of the
profile a fit may rest on (``job_board.briefs.copied_words``), and those left out are
counted, so that the page can say so.
"""

from pydantic import BaseModel, Field

from job_board.briefs.copied_words import Source, copied_from
from job_board.briefs.draft import Draft, Fit, Gap


class CheckedFit(Fit):
    """A fit whose words were found."""

    found_in: Source


class Brief(BaseModel):
    """What a model wrote about one job for one person, as lines of plain text."""

    job: list[str]
    fits: list[CheckedFit]
    gaps: list[Gap]
    questions: list[str]
    not_said: list[str]
    dropped: int = Field(
        description="How many fits were left out, because the words each was said to rest on "
        "are in neither the resume nor the profile."
    )


def checked(draft: Draft, *, resume: str, own_lines: str) -> Brief:
    """The brief a draft makes, against the resume and the profile's lines it was written from."""
    fits = [
        CheckedFit(**fit.model_dump(), found_in=found_in)
        for fit in draft.fits
        if (found_in := copied_from(fit.words, resume, own_lines)) is not None
    ]
    return Brief(
        job=draft.job,
        fits=fits,
        gaps=draft.gaps,
        questions=draft.questions,
        not_said=draft.not_said,
        dropped=len(draft.fits) - len(fits),
    )
