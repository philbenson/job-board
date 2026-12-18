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
from job_board.title_filters.languages import known_from, languages_in, names_any
from job_board.title_filters.levels import JUNIOR, TRAINING, junior_in, names_a_level, training_in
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
    def role_words(self) -> tuple[str, ...]:
        return words(role_part(self.title))


@dataclass(frozen=True)
class Seeker:
    """One person as the checks see them."""

    # The person's own words, kept out of every repr and so out of every traceback.
    profile: Profile = field(repr=False)
    own_words: tuple[str, ...] = field(repr=False)

    @cached_property
    def wanted_titles(self) -> tuple[tuple[str, ...], ...]:
        """The words of each target and nearby title."""
        nearby = self.profile.title_range.nearby_titles if self.profile.title_range else []
        return tuple(words(title) for title in (*self.profile.target_titles, *nearby))


type Check = Callable[[PostingHead], Drop | None]

_SHORTENED = {"sr": "senior", "jr": "junior"}


def _in_full(title_words: tuple[str, ...]) -> tuple[str, ...]:
    """The words with a shortened level written out."""
    return tuple(_SHORTENED.get(word, word) for word in title_words)


def by_own_words(seeker: Seeker) -> Check:
    """Drops a title whose role part holds a word or phrase on the person's list.

    Only the role part, so a team's name after it drops nothing. A role part
    that holds one of their target or nearby titles is what they asked for,
    whatever else it says, and is kept; "Sr." there is "Senior", and "Jr."
    "Junior", on either side.
    """
    phrases = [(entry, words(entry)) for entry in seeker.own_words]
    wanted = [_in_full(title) for title in seeker.wanted_titles]

    def check(posting: PostingHead) -> Drop | None:
        role = posting.role_words
        found = next((entry for entry, phrase in phrases if contains(role, phrase)), None)
        if found is None or any(contains(_in_full(role), title) for title in wanted):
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
    wanted = seeker.wanted_titles
    wants_training = any(names_a_level(title, TRAINING) for title in wanted)
    wants_junior = any(names_a_level(title, JUNIOR) for title in wanted)
    lower_ok = title_range is None or title_range.lower_level_ok

    def check(posting: PostingHead) -> Drop | None:
        if wants_training:
            return None
        found = training_in(posting.title_words)
        if found is None and not (wants_junior or lower_ok):
            found = junior_in(posting.title, posting.title_words)
        return None if found is None else Drop("level", found)

    return check


def by_language(seeker: Seeker) -> Check:
    """Drops a title that names programming languages, none of them among the person's skills.

    It waits until their skills name a language this code knows: before that,
    nothing says which ones they lack. A title that holds any of their skills
    as whole words is kept, so "C/C++" is for someone who knows C, and "Ruby on
    Rails" for someone who knows Rails.
    """
    listed = seeker.profile.skills.skills if seeker.profile.skills else []
    skills = [words(skill.name) for skill in listed]
    known = {language for skill in skills for language in known_from(skill)}

    def check(posting: PostingHead) -> Drop | None:
        title = posting.title_words
        asked = languages_in(title) if known else []
        if not asked or names_any(title, known) or any(contains(title, skill) for skill in skills):
            return None
        return Drop("language", asked[0])

    return check
