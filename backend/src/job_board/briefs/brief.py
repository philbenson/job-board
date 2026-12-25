"""A brief as it is kept and shown: a model's draft, once each fit was held to its own words.

Invariant: no fit is kept but one whose words were found in the resume or among the skills
in the profile (``job_board.briefs.copied_words``). Those whose words were not, and those
that could not be used at all (``job_board.briefs.draft``), are counted together, so that
the page can say so. Words that were not found may still be there, so nothing here or on
the page says that they are not.
"""

from pydantic import BaseModel, Field

from job_board.briefs.copied_words import OwnWords, Source
from job_board.briefs.draft import Fit, Gap, ReadDraft


class CheckedFit(Fit):
    """A fit whose words were found."""

    found_in: Source


# Invariant: a kept brief (``LeadWriting.document``) is read back as this model however
# old it is. A new field, here or in a model it holds, takes a default, and a field or
# one of its values goes only with a migration of the kept ones.
class Brief(BaseModel):
    """What a model wrote about one job for one person, as lines of plain text."""

    job: list[str]
    fits: list[CheckedFit]
    gaps: list[Gap]
    questions: list[str]
    not_said: list[str]
    dropped: int = Field(
        description="How many fits were left out, each because the words it was said to rest "
        "on were not found in the resume or among the skills in the profile, or because it was "
        "too long or lacked a part."
    )


def checked(read: ReadDraft, *, resume: str, skills: str) -> Brief:
    """The brief a draft makes, held to the resume and the skills it was written from."""
    draft = read.draft
    own = OwnWords(resume=resume, skills=skills)
    fits = [
        CheckedFit(**fit.model_dump(), found_in=found_in)
        for fit in draft.fits
        if (found_in := own.source_of(fit.words)) is not None
    ]
    return Brief(
        job=draft.job,
        fits=fits,
        gaps=draft.gaps,
        questions=draft.questions,
        not_said=draft.not_said,
        dropped=read.unusable_fits + len(draft.fits) - len(fits),
    )
