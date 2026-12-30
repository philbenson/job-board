"""The word that names the role in a title, wherever the title puts it.

A title may give the place, the shift or the team first: "ICU - Nurse". So its parts are
read from the left, and each gives its last word that is no level, up to the first whose word
is a role. What follows that one is a team or a subject: "Recruiter, Security" names no guard.
The search and the check of a person's own words both read a title so, or the check would
drop what the search finds.

What this gets wrong:

- A role that ``ROLES`` does not list ends nothing, so the subject after it is read as a
  role too: "Paralegal, Sales Counsel" is read as counsel.
- A later part gives its last word alone, so "ICU - Nurse Practitioner" is missed by a
  search for "Nurse". Its other words are as often a team's: "Barista - Marketing Floor".
"""

from job_board.titles.reading import parts, role_part
from job_board.titles.title_spelling import LEVELS, LEVELS_AT_AN_END, SMALL_WORDS, spelled

# The words that end the name of a role most often, singular.
ROLES = frozenset(
    {
        *("accountant", "administrator", "advisor", "agent", "aide", "analyst", "architect"),
        *("assistant", "associate", "attorney", "buyer", "chief", "clerk", "consultant", "cook"),
        *("coordinator", "counsel", "designer", "developer", "director", "driver", "editor"),
        *("engineer", "executive", "generalist", "head", "intern", "lead", "manager", "member"),
        *("nurse", "officer", "operator", "partner", "planner", "practitioner", "president"),
        *("principal", "producer", "recruiter", "representative", "researcher", "scientist"),
        *("specialist", "strategist", "supervisor", "teacher", "technician", "therapist"),
        *("trainer", "writer"),
    }
)


def role_words(part: str) -> list[str]:
    """The words of the role a part names, without what it is of: "Director of Sales"."""
    found: list[str] = []
    for word in spelled(part):
        if found and word in SMALL_WORDS:
            break
        if word not in LEVELS | SMALL_WORDS:
            found.append(word)
    return found


def _beside_the_level(said: list[str]) -> list[str]:
    return [word for word in said if word not in LEVELS_AT_AN_END]


def _names_a_role(part: str) -> bool:
    said = role_words(part)
    beside_the_level = _beside_the_level(said)
    # The role is the last word, even one that is a level too ("Team Lead"), or else the last
    # before a level: "Engineer Staff".
    return bool(beside_the_level) and not ROLES.isdisjoint({said[-1], beside_the_level[-1]})


def parts_through_role(title: str) -> list[str]:
    """The parts of a title up to and with the first that names a role."""
    found: list[str] = []
    for part in parts(title):
        found.append(part)
        if _names_a_role(part):
            break
    return found


def roles_named(title: str) -> frozenset[str]:
    """The last word of each part that is no level, up to the first part that names a role."""
    read = [said for part in parts_through_role(title) if (said := role_words(part))]
    return frozenset((_beside_the_level(said) or said)[-1] for said in read)


def role_of(title: str) -> str:
    """The part of a title that names its role: its role part, unless only a later one does."""
    first = role_part(title)
    if _names_a_role(first):
        return first
    return next((part for part in parts_through_role(title) if _names_a_role(part)), first)
