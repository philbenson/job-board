"""The levels a title may name that a person can be past, and where the word is no level.

Two groups in order: training, such as an internship, and above it junior,
which a new graduate's job is too, being a lasting one. Higher levels are not
here, since none is ever dropped.

Both lists leave out words that as often name something else: "co-op" a shop,
"graduate" and "student" a university's own staff.
"""

import re
from collections.abc import Iterator
from itertools import dropwhile

from job_board.titles import contains, words

type Phrase = tuple[str, ...]


def _phrases(*names: str) -> tuple[Phrase, ...]:
    return tuple(words(name) for name in names)


_TRAINING_PROGRAMMES = _phrases(
    *("internship", "internships"),
    *("apprenticeship", "apprenticeships"),
    *("traineeship", "traineeships"),
)
TRAINING = (
    *_phrases("intern", "interns", "apprentice", "apprentices", "trainee", "trainees"),
    *_TRAINING_PROGRAMMES,
)
JUNIOR = _phrases(
    *("junior", "jr", "jnr", "entry-level", "entry level"),
    *("new grad", "new grads", "new graduate", "new graduates"),
)

# "Internship Program Coordinator" runs the internships. Not after a bare
# "intern": "Intern, Program Manager" is an intern's own job.
_RUNS_IT = frozenset(
    {
        *("coordinator", "manager", "director", "lead", "specialist"),
        *("administrator", "advisor", "recruiter", "officer"),
    }
)
_PROGRAMME = frozenset({"program", "programs", "programme", "programmes"})
# "Junior High", "Junior Varsity": a school, a team or a club.
_JUNIOR_SCHOOL = frozenset({"high", "college", "varsity", "achievement", "league"})

# What joins two levels in one title, and what may stand between them.
_JOINS = frozenset({"/", ",", "or", "to", "and"})
_BETWEEN = frozenset({"mid", "mid-level", "middle", "intermediate", "level"})
_HIGHER = frozenset({"senior", "sr", "staff", "principal", "lead"})


def names_a_level(title_words: Phrase, level: tuple[Phrase, ...]) -> bool:
    """Whether a title a person wants names this level, read as widely as can be."""
    return any(contains(title_words, phrase) for phrase in level)


def training_in(title_words: Phrase) -> str | None:
    """The first of TRAINING the title names as its level, not as what the job runs."""
    for phrase in TRAINING:
        for end in _ends(title_words, phrase):
            after = title_words[end : end + 2]
            runs = after[1:] if after and after[0] in _PROGRAMME else after[:1]
            if not (phrase in _TRAINING_PROGRAMMES and runs and runs[0] in _RUNS_IT):
                return " ".join(phrase)
    return None


def junior_in(title: str, title_words: Phrase) -> str | None:
    """The first of JUNIOR the title names as its level.

    Not where it names a school, nor where the title is open up to a higher
    level: "Junior/Senior", "Junior, Mid or Senior", "Entry Level to Staff", or
    "Junior Engineer / Senior Engineer", one job named once at each level.
    """
    if not names_a_level(title_words, JUNIOR):
        return None  # nearly every title, told without reading it a second time
    read = _with_joins(title)
    for phrase in JUNIOR:
        for end in _ends(read, phrase):
            after, before = read[end:], read[: end - len(phrase)]
            if phrase == ("junior",) and after and after[0] in _JUNIOR_SCHOOL:
                continue
            if not (
                _reaches_higher(after)
                or _reaches_higher(before[::-1])
                or _named_again_higher(before, after)
            ):
                return " ".join(phrase)
    return None


def _ends(title_words: Phrase, phrase: Phrase) -> Iterator[int]:
    """Where each place the phrase stands in the title ends."""
    for end in range(len(phrase), len(title_words) + 1):
        if title_words[end - len(phrase) : end] == phrase:
            yield end


def _with_joins(title: str) -> Phrase:
    """The title's words, with each slash and comma between them kept as a word."""
    return tuple(
        word
        for part in re.split(r"([/,])", title)
        for word in ((part,) if part in {"/", ","} else words(part))
    )


def _reaches_higher(beside: Phrase) -> bool:
    """Whether these words, read away from a junior one, join it to a higher level."""
    joined = False
    for word in beside:
        if word in _HIGHER:
            return joined  # "Junior Staff Accountant" joins nothing
        if word in _JOINS:
            joined = True
        elif word not in _BETWEEN:
            return False
    return False


def _named_again_higher(before: Phrase, after: Phrase) -> bool:
    """Whether the job these words put after a junior level is joined to itself at a higher one.

    "Junior Engineer / Senior Engineer", in either order. The job's words must
    stand whole after both levels: "Junior Accountant, Lead Generation" is not
    open to a lead.
    """
    earlier = _without_joins_first(before[::-1])[::-1]
    joined_before = len(earlier) < len(before)
    for length in range(1, len(after) + 1):
        job, rest = after[:length], after[length:]
        later = _without_joins_first(rest)
        if len(later) < len(rest) and _is_higher(later[: length + 1], job):
            return True
        if joined_before and _is_higher(earlier[-length - 1 :], job):
            return True
    return False


def _is_higher(named: Phrase, job: Phrase) -> bool:
    """Whether these words are a higher level and then the job, and nothing else."""
    return bool(named) and named[0] in _HIGHER and named[1:] == job


def _without_joins_first(these: Phrase) -> Phrase:
    return tuple(dropwhile(_JOINS.__contains__, these))
