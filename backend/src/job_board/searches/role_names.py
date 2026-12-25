"""The word that names the role in a title, wherever the title puts it.

A title may give the place, the shift or the team first: "ICU - Nurse". So the
parts between its signs are read from the left, and each gives the word it ends
with, up to the first whose word is a role. What follows that one is a team or
a subject: "Recruiter, Security" names a recruiter and no guard.

What this gets wrong: a role that ``_ROLES`` does not list ends nothing, so the
subject after it is read as a role too.
"""

from job_board.searches.title_spelling import LEVELS, LEVELS_AT_AN_END, SMALL_WORDS, spelled
from job_board.titles import parts

# The words that end the name of a role most often, singular.
_ROLES = frozenset(
    {
        *("accountant", "administrator", "advisor", "agent", "analyst", "architect", "assistant"),
        *("associate", "attorney", "buyer", "chief", "clerk", "consultant", "coordinator"),
        *("counsel", "designer", "developer", "director", "driver", "editor", "engineer"),
        *("executive", "generalist", "head", "intern", "lead", "manager", "member", "nurse"),
        *("officer", "operator", "partner", "planner", "president", "principal", "producer"),
        *("recruiter", "representative", "researcher", "scientist", "specialist", "strategist"),
        *("supervisor", "teacher", "technician", "therapist", "trainer", "writer"),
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


def roles_named(title: str) -> frozenset[str]:
    """The word that ends each part of a title, up to the first that names a role."""
    found: set[str] = set()
    for part in parts(title):
        said = role_words(part)
        if not said:
            continue
        beside_the_level = [word for word in said if word not in LEVELS_AT_AN_END]
        found.add((beside_the_level or said)[-1])
        if beside_the_level and not _ROLES.isdisjoint({said[-1], beside_the_level[-1]}):
            break
    return frozenset(found)
