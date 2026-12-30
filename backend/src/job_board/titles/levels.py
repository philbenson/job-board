"""The levels a title may name that a person can be past, and where the word is no level.

Two groups in order: training, such as an internship, and above it junior,
which a new graduate's job is too, being a lasting one. Higher levels are not
here, since none is ever dropped: their words, which a search looks past, are in
``LEVELS`` and ``LEVELS_AT_AN_END`` in ``titles/title_spelling.py``.

Both lists leave out words that as often name something else: "co-op" a shop,
"graduate" and "student" a university's own staff.
"""

import re
from collections.abc import Iterator
from itertools import dropwhile, takewhile

from job_board.titles.reading import contains, parts, role_part, shown, words
from job_board.titles.role_names import role_of

type Phrase = tuple[str, ...]


def _phrases(*names: str) -> tuple[Phrase, ...]:
    return tuple(words(name) for name in names)


_PLURAL_PROGRAMMES = _phrases("internships", "apprenticeships", "traineeships")
_TRAINING_PROGRAMMES = (
    *_phrases("internship", "apprenticeship", "traineeship"),
    *_PLURAL_PROGRAMMES,
)
TRAINING = (
    *_phrases("intern", "interns", "apprentice", "apprentices", "trainee", "trainees"),
    *_TRAINING_PROGRAMMES,
)
JUNIOR = _phrases(
    *("junior", "jr", "jnr", "entry-level", "entry level"),
    *("new grad", "new grads", "new graduate", "new graduates"),
)

# "Internship Program Coordinator" runs the internships, and so does "Manager,
# Internship Programs". Not after a bare "intern": "Intern, Program Manager" is
# an intern's own job.
_RUNS_IT = frozenset(
    {
        *("coordinator", "manager", "mgr", "director", "head", "lead", "specialist"),
        *("administrator", "advisor", "recruiter", "officer"),
    }
)
# Right after the name, "head" without "of" as often begins something else:
# "Internship - Head Office", "Apprenticeship - Head Chef".
_RUNS_IT_AFTER_ITS_NAME = (*((word,) for word in _RUNS_IT - {"head"}), ("head", "of"))
_PROGRAMME = frozenset({"program", "programs", "programme", "programmes"})
_ONLY_A_PROGRAMME = frozenset(
    {*_PLURAL_PROGRAMMES, *((*phrase, word) for phrase in TRAINING for word in _PROGRAMME)}
)
# "Recruiter, Interns" and "Recruiting Manager, Interns" hire them.
_RECRUITING = "recruiting"
_RECRUITER = frozenset({"recruiter", "recruiters", _RECRUITING})
_RECRUITED = frozenset({"and", "or", *(word for phrase in TRAINING + JUNIOR for word in phrase)})
# "Junior High", "Junior Varsity": a school, a team or a club.
_JUNIOR_SCHOOL = frozenset({"high", "college", "varsity", "achievement", "league"})

# What joins two levels in one title, and what may stand between them. A comma
# stands for a dash too, since a title puts a remark after either, and a slash
# for "&" and "+". The plus right after a word is a join of its own: "Junior+".
_REMARK, _EITHER, _AND_UP = ",", "/", "+"
_JOINS = frozenset({_REMARK, _EITHER, _AND_UP, "or", "to", "and", "through", "thru"})
_SIGNS = re.compile(
    r"(?P<and_up>(?<=\w)\+(?!\+))"  # and not one of the two of "C++"
    r"|(?P<either>[/&]|\s\+\s)"
    # A hyphen inside a word joins its halves: "Entry-Level".
    r"|[,\u2012-\u2015]|\s-|-\s|(?<=\.)-"
)
_BETWEEN = frozenset({"mid", "mid-level", "middle", "intermediate", "level"})
_HIGHER = frozenset({"senior", "sr", "staff", "principal", "lead"})
# "Caregiver, Entry Level - Senior Living": after a remark's sign, a field of
# work. "Junior/Senior Housing Officer" is still two levels.
_NO_LEVEL_BEFORE = frozenset({"living", "care", "housing", "citizens", "generation"})


def names_a_level(title_words: Phrase, level: tuple[Phrase, ...]) -> bool:
    """Whether a title a person wants names this level, read as widely as can be."""
    return any(contains(title_words, phrase) for phrase in level)


def training_in(title: str, title_words: Phrase) -> str | None:
    """The first of TRAINING the title names as its level, not as what the job runs."""
    for phrase in TRAINING:
        if not contains(title_words, phrase) or _is_who_it_hires(title, phrase):
            continue
        run = _where_it_runs_one(title)
        for end in _ends(title_words, phrase):
            after = title_words[end:]
            a_programme = bool(after) and after[0] in _PROGRAMME
            if end in run and (a_programme or phrase in _PLURAL_PROGRAMMES):
                continue
            role = after[1:] if a_programme else after
            runs_it = any(role[: len(name)] == name for name in _RUNS_IT_AFTER_ITS_NAME)
            if not (phrase in _TRAINING_PROGRAMMES and runs_it):
                return " ".join(phrase)
    return None


def _where_it_runs_one(title: str) -> frozenset[int]:
    """After how many of the title's words a programme named there is one the job runs.

    In its role or after it, in "Head of Internships" and "Remote - Program Manager,
    Internships". Before it only in a part that names nothing else, and only if the role
    names a programme too: "Internship Programs - Program Manager", since "Internship
    Program - Product Manager" is as often the trainee's own job. Nowhere if the role
    runs none: "Program Intern, Internship Program", "Manager Trainee Program". One
    internship is still the job's own level, whatever the role: "Marketing Manager,
    Internship".
    """
    role = words(role_of(title))
    without_what_it_is_of = tuple(takewhile("of".__ne__, role))
    if _RUNS_IT.isdisjoint(role) or names_a_level(without_what_it_is_of, TRAINING):
        return frozenset()
    before: set[int] = set()
    read = 0
    for said in map(words, parts(title)):
        if said == role:
            return frozenset({*before, *range(read + 1, len(words(title)) + 1)})
        if said in _ONLY_A_PROGRAMME and not _PROGRAMME.isdisjoint(role):
            before.update(range(read + 1, read + len(said) + 1))
        read += len(said)
    return frozenset()


def junior_in(title: str, title_words: Phrase) -> str | None:
    """The first of JUNIOR the title names as its level.

    Not where it names a school, ends a person's name or says whom a recruiter
    hires, nor where the title is open up to a higher level: "Junior/Senior",
    "Junior, Mid or Senior", "Entry Level to Staff", "Junior+", or "Junior
    Engineer / Senior Engineer", one job named once at each level.
    """
    if not names_a_level(title_words, JUNIOR):
        return None  # nearly every title, told without reading it a second time
    read = _with_joins(title)
    for phrase in JUNIOR:
        if _is_who_it_hires(title, phrase) or (phrase == ("jr",) and _ends_a_name(title)):
            continue
        for end in _ends(read, phrase):
            after, before = read[end:], read[: end - len(phrase)]
            if phrase == ("junior",) and after and after[0] in _JUNIOR_SCHOOL:
                continue
            if not (
                after[:1] == (_AND_UP,)
                or _reaches_higher(after)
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


def _is_who_it_hires(title: str, level: Phrase) -> bool:
    """Whether this level, named beside a recruiter's role, is that of the people they hire.

    "Recruiter (Interns)" and "Recruiter, Entry Level Hiring". Alone and of one
    person it is the recruiter's own: "Recruiter (Internship)". Any role hires
    whom it is said to recruit: "Senior Manager, New Grad Recruiting". Within the
    role that is read of training alone, and of a role that could run it: "Intern
    Recruiting Coordinator", where "Junior Recruiting Coordinator" is a junior one.
    """
    role = words(role_of(title))
    if contains(role, level):
        recruits = contains(_whom_it_recruits(role), level) and not _RUNS_IT.isdisjoint(role)
        return recruits and level in TRAINING
    if _RECRUITER.isdisjoint(role):
        # In one part: "Engineer (New Grad) - Recruiting Platform" hires nobody.
        return any(contains(_whom_it_recruits(words(part)), level) for part in parts(title))
    return level[-1].endswith("s") or not _stands_alone(title, level)


def _whom_it_recruits(said: Phrase) -> Phrase:
    """The levels right before "recruiting" in a part: "Intern and New Grad Recruiting"."""
    if _RECRUITING not in said:
        return ()
    before = said[: said.index(_RECRUITING)]
    return tuple(takewhile(_RECRUITED.__contains__, before[::-1]))[::-1]


def _ends_a_name(title: str) -> bool:
    """Whether the title's "Jr" is somebody's: "Nurse, Martin Luther King Jr. Hospital".

    It is a level in the title's role, alone in its part, or first in it: "Engineer
    - Jr. Backend". So "King, Jr. Hospital", with a comma, is read as a level too.
    """
    level = ("jr",)
    return not (
        contains(words(role_part(title)), level)
        or _stands_alone(title, level)
        or any(words(part)[:1] == level for part in parts(title))
    )


def _stands_alone(title: str, level: Phrase) -> bool:
    """Whether a part of the title says this level and at most another beside it."""
    return any(
        contains(said, level) and {*said} <= {*level} | _JOINS | _BETWEEN
        for said in map(_with_joins, parts(title))
    )


def _with_joins(title: str) -> Phrase:
    """The title's words, with each sign that joins two of them kept as a word."""
    title = shown(title)
    found: list[str] = []
    start = 0
    for sign in _SIGNS.finditer(title):
        kind = _AND_UP if sign["and_up"] else _EITHER if sign["either"] else _REMARK
        found += [*words(title[start : sign.start()]), kind]
        start = sign.end()
    return (*found, *words(title[start:]))


def _reaches_higher(beside: Phrase) -> bool:
    """Whether these words, read away from a junior one, join it to a higher level."""
    joined: str | None = None
    for at, word in enumerate(beside):
        if word in _HIGHER:
            if joined == _REMARK and not _NO_LEVEL_BEFORE.isdisjoint(beside[at + 1 : at + 2]):
                return False
            return joined is not None  # "Junior Staff Accountant" joins nothing
        if word in _JOINS:
            joined = word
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
