"""The words a person has ruled out of a job title: the list's rules, and where it is kept."""

from typing import Annotated

from pydantic import AfterValidator, Field
from pydantic_core import PydanticCustomError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import FilterWordsRow
from job_board.profile_rules import checked_text, distinct_and_capped, sent_limit
from job_board.profile_sections import MAX_TITLE_LENGTH, Section
from job_board.titles import words

MAX_FILTER_WORDS = 50  # a short list; each one past a few dozen drops little the rest do not


def _readable(entry: str) -> str:
    # A title is matched by its words, so an entry of signs alone would sit in
    # the list and never drop anything.
    if not words(entry):
        raise PydanticCustomError("word_unreadable", "A word must have a letter or a number in it")
    return entry


FilterWord = Annotated[
    str,
    # As long as a title, since an entry may be one whole.
    AfterValidator(checked_text("a word", MAX_TITLE_LENGTH)),
    AfterValidator(_readable),
]


class FilterWords(Section):
    """The person's list, replaced whole. An empty one rules nothing out."""

    words: Annotated[
        list[FilterWord],
        Field(
            max_length=sent_limit(MAX_FILTER_WORDS),
            description=(
                "Words or phrases that rule a job title out when the part of it naming the role"
                f" holds one, each up to {MAX_TITLE_LENGTH} characters; at most"
                f" {MAX_FILTER_WORDS}."
            ),
        ),
        # Two entries read as the same words would drop the same titles.
        AfterValidator(distinct_and_capped("words", MAX_FILTER_WORDS, words)),
    ]


async def stored_words(session: AsyncSession, person_id: int) -> tuple[str, ...]:
    """The person's saved list, empty when they never saved one."""
    found = await session.scalar(
        select(FilterWordsRow.words).where(FilterWordsRow.person_id == person_id)
    )
    return tuple(found or ())


async def save_words(session: AsyncSession, person_id: int, entries: list[str]) -> None:
    """Replaces the person's list, already checked by ``FilterWords``."""
    new_row = insert(FilterWordsRow).values(person_id=person_id, words=entries)
    await session.execute(
        new_row.on_conflict_do_update(
            index_elements=[FilterWordsRow.person_id],
            set_={
                FilterWordsRow.words: new_row.excluded.words,
                FilterWordsRow.updated_at: func.now(),
            },
        )
    )
