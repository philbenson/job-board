"""The checks that drop a posting by its title, each from a person to a verdict.

A check is made once for a person, which reads their words, titles and skills,
and then asked about each posting, which costs a few microseconds. It answers
the drop, naming its kind and the word that did it, or None.

Invariant: only what a title says is read. A source's own level tag is wrong
often enough, a staff role tagged entry level, that no check is given one.

Invariant: no check drops a higher level than the person asked for. That is
the scorer's to judge, with the whole posting in front of it.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal

from job_board.profiles import Profile
from job_board.searches.role_names import role_of
from job_board.searches.title_spelling import (
    ENGAGEMENTS,
    LEVELS,
    LEVELS_AT_AN_END,
    SMALL_WORDS,
    one_spelling,
)
from job_board.title_filters.languages import (
    known_by_what_it_is_written_in,
    known_from,
    languages_in,
    names_any,
)
from job_board.title_filters.levels import JUNIOR, TRAINING, junior_in, names_a_level, training_in
from job_board.title_filters.wanted_titles import wanted_titles
from job_board.titles import contains, role_part, words

# What dropped a posting: a word on the person's own list, a level below the
# one they want, or a programming language they do not have.
type DropKind = Literal["word", "level", "language"]


@dataclass(frozen=True)
class Drop:
    kind: DropKind
    word: str  # what did it, as the person is told: "sales", "junior", "Ruby"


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
        """The part that names the role, after a first part that says only how it is held.

        "Senior - Software Engineer" and "Contract: Software Engineer" are read as
        "Senior Software Engineer" and "Contract Software Engineer" are.
        """
        first, role = role_part(self.title), role_of(self.title)
        return f"{first} {role}" if first != role and _says_how_it_is_held(first) else role

    @cached_property
    def role_words(self) -> tuple[str, ...]:
        return words(self.role)

    @cached_property
    def role_in_one_spelling(self) -> tuple[str, ...]:
        return one_spelling(self.role)


@dataclass(frozen=True)
class Seeker:
    """One person as the checks see them."""

    # The person's own words, kept out of every repr and so out of every traceback.
    profile: Profile = field(repr=False)
    own_words: tuple[str, ...] = field(repr=False)

    @cached_property
    def typed_titles(self) -> tuple[str, ...]:
        """Each target and nearby title, as the person typed it."""
        nearby = self.profile.title_range.nearby_titles if self.profile.title_range else []
        return (*self.profile.target_titles, *nearby)


type Check = Callable[[PostingHead], Drop | None]


def _says_how_it_is_held(part: str) -> bool:
    """Whether a part of a title says a level or a kind of engagement and nothing else."""
    return {*one_spelling(part)} <= LEVELS | LEVELS_AT_AN_END | ENGAGEMENTS | SMALL_WORDS


def by_own_words(seeker: Seeker) -> Check:
    """Drops a title whose role holds a word or phrase on the person's list.

    "Senior" drops "Sr." too, and "engineer" "Engineers", as ``one_spelling`` says.
    Only ``PostingHead.role`` is read, so a team or a place named before the role
    or after it drops nothing. A posting that is one of their target or nearby
    titles is what they asked for, whatever else its role says, and is kept;
    ``wanted_titles`` says when it is.
    """
    phrases = [(entry, words(entry), one_spelling(entry)) for entry in seeker.own_words]
    wanted = wanted_titles(seeker.typed_titles)

    def check(posting: PostingHead) -> Drop | None:
        role, in_one_spelling = posting.role_words, posting.role_in_one_spelling
        found = next(
            (
                entry
                for entry, phrase, respelled in phrases
                if contains(role, phrase) or contains(in_one_spelling, respelled)
            ),
            None,
        )
        if found is None or wanted.names(posting.title):
            return None
        return Drop("word", found)

    return check


def by_level(seeker: Seeker) -> Check:
    """Drops a title that names a level below the person's, anywhere in it.

    Training is the lowest level and junior the next, so someone whose target
    or nearby title names training loses neither, and someone who wants junior,
    by such a title or by saying a role one level down is fine, loses training
    alone. Junior waits for an answer on how far they will look: until there is
    one, nothing says it is below them, and a job lost unseen is the worse
    mistake. ``levels`` says where a level's word is no level.
    """
    title_range = seeker.profile.title_range
    wanted = [words(title) for title in seeker.typed_titles]
    wants_training = any(names_a_level(title, TRAINING) for title in wanted)
    wants_junior = any(names_a_level(title, JUNIOR) for title in wanted)
    lower_ok = title_range is None or title_range.lower_level_ok

    def check(posting: PostingHead) -> Drop | None:
        if wants_training:
            return None
        found = training_in(posting.title, posting.title_words)
        if found is None and not (wants_junior or lower_ok):
            found = junior_in(posting.title, posting.title_words)
        return None if found is None else Drop("level", found)

    return check


def by_language(seeker: Seeker) -> Check:
    """Drops a title that names programming languages, none of them among the person's skills.

    It waits until their skills name a language this code knows: before that,
    nothing says which ones they lack. Django says that they know Python, and
    not that they know nothing else. A title that holds any of their skills
    as whole words is kept, so "C/C++" is for someone who knows C, and "Ruby on
    Rails" for someone who knows Rails.
    """
    listed = seeker.profile.skills.skills if seeker.profile.skills else []
    skills = [words(skill.name) for skill in listed]
    known = {language for skill in skills for language in known_from(skill)}
    if known:
        known = known.union(*map(known_by_what_it_is_written_in, skills))

    def check(posting: PostingHead) -> Drop | None:
        title = posting.title_words
        asked = languages_in(title) if known else []
        if not asked or names_any(title, known) or any(contains(title, skill) for skill in skills):
            return None
        return Drop("language", asked[0])

    return check
