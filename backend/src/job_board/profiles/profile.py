"""A person's profile: one document per person, written a section at a time.

The document grows by sections. Every section has a default, so a document
written before a section existed still reads. Reading ignores keys it does not
know, inside a section as at the top, so a section or a field that only newer
code has, or one since taken out, does not stop it. A value is not ignored: one
choice that this code does not know, or one text or list over its limits, and
the whole document is refused, so ``sections.py`` says how to ship a
new choice or a higher limit. Requests are strict instead: a body with a key
it does not name is refused.

Invariant: a section nobody has saved reads as unanswered, null, never as an
empty answer; a saved section is an answer even when its lists are empty. The
target titles are the exception: they read as an empty list until saved.

Invariant: a write changes only its own section, and only in the row of the
person it is given. It sets that one key inside the stored document in the database,
in the same statement that adds the row when there is none, so a section
written by another route, or by newer code, survives it untouched.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Text, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import ProfileRow
from job_board.profiles.sections import (
    STORED,
    TARGET_TITLES,
    Companies,
    DealBreakers,
    Gaps,
    OwnRules,
    Pay,
    Places,
    Skills,
    TitleRange,
)

__all__ = [
    "Profile",
    "save_section",
    "stored_profile",
]

UNANSWERED = "Null until the person saves this section."


class Profile(BaseModel):
    """The whole profile, as stored and as answered."""

    # Every section is always in the answer, so the description marks it
    # required there even though a stored document may lack it.
    model_config = ConfigDict(extra="ignore", json_schema_serialization_defaults_required=True)

    target_titles: list[str] = Field(default_factory=list, description=TARGET_TITLES)
    title_range: TitleRange | None = Field(default=None, description=UNANSWERED)
    places: Places | None = Field(default=None, description=UNANSWERED)
    pay: Pay | None = Field(default=None, description=UNANSWERED)
    skills: Skills | None = Field(default=None, description=UNANSWERED)
    gaps: Gaps | None = Field(default=None, description=UNANSWERED)
    deal_breakers: DealBreakers | None = Field(default=None, description=UNANSWERED)
    companies: Companies | None = Field(default=None, description=UNANSWERED)
    own_rules: OwnRules | None = Field(default=None, description=UNANSWERED)


def stored_profile(document: Any) -> Profile:
    """The profile a stored document holds, ignoring every key this code does not know.

    A value this code refuses, under a key it does know, raises pydantic's ``ValidationError``
    for the whole document.
    """
    # A section's own body refuses keys it does not name; reading overrides
    # that at every depth, so a field that only newer code has is left out here.
    return Profile.model_validate(document, extra="ignore", context=STORED)


async def profile_of(session: AsyncSession, person_id: int) -> Profile:
    """The person's profile as stored, or an empty one before their first save."""
    document = await session.scalar(
        select(ProfileRow.document).where(ProfileRow.person_id == person_id)
    )
    return Profile() if document is None else stored_profile(document)


async def save_section(
    session: AsyncSession, person_id: int, section: str, value: object
) -> Profile:
    """Sets one section of the person's stored document and answers the profile as stored.

    ``section`` is the Profile field the caller owns and ``value`` its JSON form,
    already checked by that section's request model: this checks nothing. The
    routes and the interviewer's tools write through it alone.
    """
    new_row = insert(ProfileRow).values(person_id=person_id, document={section: value})
    # One statement, so two saves at once cannot interleave a read and a write:
    # the row is added holding only this section, or the stored document gets
    # this one key set with jsonb_set and keeps every other key it holds.
    save = new_row.on_conflict_do_update(
        index_elements=[ProfileRow.person_id],
        set_={
            ProfileRow.document: func.jsonb_set(
                ProfileRow.document,
                literal([section], ARRAY(Text)),
                new_row.excluded.document[section],
            ),
            ProfileRow.updated_at: func.now(),
        },
    ).returning(ProfileRow.document)
    document = await session.scalar(save)
    # Read before committing: a stored section that its rules refuse fails the
    # save here, and it is rolled back, so a failed answer means nothing
    # changed.
    profile = stored_profile(document)
    await session.commit()
    return profile
