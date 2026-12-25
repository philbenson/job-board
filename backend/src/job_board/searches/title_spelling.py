"""The words of a title with every spelling of one thing made the same, and which name a level.

Both sides of a comparison go through ``spelled``: what a person typed, and
what a posting says.
"""

from job_board.titles import role_part, words

# Spellings of one thing. Those of several words are read before the single words.
_PAIRS = {
    ("back", "end"): "backend",
    ("front", "end"): "frontend",
    ("full", "stack"): "fullstack",
    ("on", "boarding"): "onboarding",
    ("entry", "level"): "entry-level",
    ("mid", "level"): "mid-level",
    ("go", "to"): "go-to",  # with the next, so that it names no language
    ("go-to", "market"): "go-to-market",
}
_SPELLINGS = {
    "back-end": "backend",
    "front-end": "frontend",
    "full-stack": "fullstack",
    "on-boarding": "onboarding",
    "co-ordinator": "coordinator",
    "ops": "operations",
    "mgr": "manager",
    "sr": "senior",
    "jr": "junior",
    "vp": "vice president",
    "hr": "human resources",
    "ae": "account executive",
    "swe": "software engineer",
    "sre": "site reliability engineer",
    "golang": "go",
    "internship": "intern",
    "internships": "intern",
    "interns": "intern",
    "administrators": "administrator",
    "analysts": "analyst",
    "assistants": "assistant",
    "associates": "associate",
    "consultants": "consultant",
    "coordinators": "coordinator",
    "developers": "developer",
    "engineers": "engineer",
    "leads": "lead",
    "managers": "manager",
    "members": "member",
    "partners": "partner",
    "representatives": "representative",
    "specialists": "specialist",
    "implementations": "implementation",
    "post-implementation": "implementation",
}

# An internship goes by its field as often as by who works in it: "Software
# Engineering Intern", "Software Engineer Intern". Elsewhere the two differ, or
# a software engineer would be sent every "Software Engineering Manager".
_WHO_WORKS_IN = {"engineering": "engineer", "development": "developer"}

# Words that only ever say how senior a role is.
LEVELS = frozenset(
    {
        *("senior", "junior", "mid", "mid-level", "midlevel", "entry-level", "intermediate"),
        "founding",
        *("i", "ii", "iii", "iv", "v", "1", "2", "3", "4", "5", "l1", "l2", "l3", "l4", "l5"),
    }
)
# Words that say it only in front of a role or after it: "Associate Account
# Manager" has a level, "Operations Associate" and "Chief of Staff" have none.
LEVELS_AT_AN_END = frozenset({"staff", "principal", "lead", "associate", "distinguished"})
SMALL_WORDS = frozenset({"a", "an", "and", "at", "for", "in", "of", "the", "to", "with"})


def spelled(title: str) -> tuple[str, ...]:
    """The title's words with every spelling of one thing made the same: "VP" is two words."""
    found: list[str] = []
    for word in words(title):
        if found and (joined := _PAIRS.get((found[-1], word))):
            found[-1] = joined
        else:
            found.extend(_SPELLINGS.get(word, word).split())
    if "intern" in found:
        found = [_WHO_WORKS_IN.get(word, word) for word in found]
    return tuple(found)


def without_levels(title: str) -> frozenset[str]:
    """The words that name the work; those of the level only when there are no others."""
    role, whole = spelled(role_part(title)), spelled(title)
    beside = whole[len(role) :]
    if whole[: len(role)] == role and set(beside) <= LEVELS | LEVELS_AT_AN_END:
        whole = role  # "Software Engineer, Staff"
    named = [word for word in whole if word not in LEVELS | SMALL_WORDS]
    while len(named) > 1 and named[0] in LEVELS_AT_AN_END:
        named.pop(0)
    return frozenset(named or whole)
