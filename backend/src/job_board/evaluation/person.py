"""A made-up person: their resume, what they say about each topic, and the profile to expect.

The interviewer chooses its own questions, so what a person says is kept by
topic, never as a list in order. Each answer names the profile fields it
gives, so a field saved before anyone gave it can be told from one that was
asked for, whatever value it holds and whatever the person says later.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from job_board.profiles.profile import Profile


@dataclass(frozen=True)
class Answer:
    """What the person says about one topic, however often they are asked."""

    topic: str  # its name, for whoever picks the answer to a question
    about: str  # what questions it answers
    says: str
    # The profile fields ``says`` gives, as ``section.field``, or
    # ``target_titles`` alone; none for small talk.
    gives: tuple[str, ...] = ()
    # Said the first time instead, when the person is vague until asked again.
    # It gives no field, so a value saved on the strength of it is a guess.
    vague_first: str | None = None


@dataclass(frozen=True)
class MadeUpPerson:
    """An invented person the interviewer is measured against.

    ``expected`` leaves a section they decline null, and ``key_words`` holds,
    for each free-text field, the words that show each of its expected items.
    """

    slug: str  # names the person in the data set and the report
    resume: str = field(repr=False)
    answers: tuple[Answer, ...] = field(repr=False)
    expected: Profile = field(repr=False)
    key_words: Mapping[str, tuple[tuple[str, ...], ...]] = field(repr=False)
    # The plain line for any question no answer fits, a declined section's among them.
    declines: str = "I'd rather not say."
