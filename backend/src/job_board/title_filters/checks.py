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
from job_board.title_filters.languages import counts_as, languages_in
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
    workplace: str | None = None  # as the source marks it: remote, hybrid or on-site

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


def by_own_words(seeker: Seeker) -> Check:
    """Drops a title whose role part holds a word or phrase on the person's list.

    Only the role part, so a team's name after it drops nothing. A role part
    that holds one of their target or nearby titles is what they asked for,
    whatever else it says, and is kept.
    """
    phrases = [(entry, words(entry)) for entry in seeker.own_words]
    wanted = seeker.wanted_titles

    def check(posting: PostingHead) -> Drop | None:
        role = posting.role_words
        found = next((entry for entry, phrase in phrases if contains(role, phrase)), None)
        if found is None or any(contains(role, title) for title in wanted):
            return None
        return Drop("word", found)

    return check


# Both lists leave out words that as often name something else: "co-op" a shop,
# "graduate" and "student" a university's own staff.
_IN_TRAINING = (
    *("intern", "interns", "internship", "internships"),
    *("apprentice", "apprentices", "apprenticeship", "apprenticeships"),
    *("trainee", "trainees", "traineeship", "traineeships"),
    *("new grad", "new grads", "new graduate", "new graduates"),
)
_JUNIOR = ("junior", "jr", "jnr", "entry-level", "entry level")


def by_level(seeker: Seeker) -> Check:
    """Drops a title that names a level below the person's, anywhere in it.

    A level named by one of their own target or nearby titles is one they want,
    and junior is fine when they said a role one level down is. Someone whose
    title is "Internship Coordinator" is dropped too: the word is all it reads.
    """
    title_range = seeker.profile.title_range
    lower_ok = title_range is not None and title_range.lower_level_ok
    levels = [_IN_TRAINING] if lower_ok else [_IN_TRAINING, _JUNIOR]
    unwanted: list[tuple[str, tuple[str, ...]]] = []
    for names in levels:
        level = [(name, words(name)) for name in names]
        wanted = any(contains(title, name) for title in seeker.wanted_titles for _, name in level)
        if not wanted:
            unwanted += level

    def check(posting: PostingHead) -> Drop | None:
        for name, phrase in unwanted:
            if contains(posting.title_words, phrase):
                return Drop("level", name)
        return None

    return check


def by_language(seeker: Seeker) -> Check:
    """Drops a title that names programming languages, none of them among the person's skills.

    It waits until their skills name a language this code knows: before that,
    nothing says which ones they lack.
    """
    skills = seeker.profile.skills.skills if seeker.profile.skills else []
    known = {
        counts_as(language) for skill in skills for language in languages_in(words(skill.name))
    }

    def check(posting: PostingHead) -> Drop | None:
        asked = languages_in(posting.title_words) if known else []
        if not asked or any(counts_as(language) in known for language in asked):
            return None
        return Drop("language", asked[0])

    return check
