"""A posting's title, company and place, and the role that its title names.

Descriptions are the bulk of a posting, so whatever reads every open one goes by this.
"""

from dataclasses import dataclass
from functools import cached_property
from itertools import takewhile

from job_board.titles.reading import parts, words
from job_board.titles.role_names import role_of
from job_board.titles.title_spelling import (
    ENGAGEMENTS,
    LEVELS,
    LEVELS_AT_AN_END,
    SMALL_WORDS,
    one_spelling,
)


@dataclass(frozen=True)
class PostingHead:
    """What a posting says at a glance, without its description."""

    id: int
    title: str
    company: str | None
    place: str | None
    workplace: str | None  # as the source marks it: remote, hybrid or on-site

    @cached_property
    def title_words(self) -> tuple[str, ...]:
        return words(self.title)

    @cached_property
    def role(self) -> str:
        """The part that names the role, after each part before it that says only how it is held.

        "Senior - Software Engineer" is read as "Senior Software Engineer" is, and
        "Remote - Senior, Contract - Software Engineer" as "Senior Contract Software
        Engineer".
        """
        role = role_of(self.title)
        before = takewhile(lambda part: words(part) != words(role), parts(self.title))
        return " ".join([*filter(_is_level_or_engagement, before), role])

    @cached_property
    def role_words(self) -> tuple[str, ...]:
        return words(self.role)

    @cached_property
    def role_in_one_spelling(self) -> tuple[str, ...]:
        return one_spelling(self.role)


def _is_level_or_engagement(part: str) -> bool:
    """Whether a part of a title says a level or a kind of engagement and nothing else."""
    return {*one_spelling(part)} <= LEVELS | LEVELS_AT_AN_END | ENGAGEMENTS | SMALL_WORDS
