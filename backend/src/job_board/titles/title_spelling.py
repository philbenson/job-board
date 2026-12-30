"""The words of a title in one spelling each, and which name a level or a kind of engagement.

Both sides of a comparison go through ``spelled``: what a person typed, and
what a posting says. A person's list of words to rule out goes through
``one_spelling`` instead, which never makes one word another. A plural is read
as one of them, by a rule, so what comes out may be no English word: "services"
and "service" are both "service", and "series" is "sery" on both sides.

What this gets wrong: "SDR" is always the sales role, so a firmware engineer for
software-defined radio is sent to someone who sells.
"""

from job_board.titles.reading import role_part, words

# Spellings of one thing. Those of several words are read before the single words.
_PAIRS = {
    ("back", "end"): "backend",
    ("front", "end"): "frontend",
    ("full", "stack"): "fullstack",
    ("on", "boarding"): "onboarding",
    ("dev", "ops"): "devops",
    ("accounts", "manager"): "account manager",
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
    "ml": "machine learning",
    "machine-learning": "machine learning",
    "qa": "quality assurance",
    "rn": "registered nurse",
    "sdr": "sales development representative",
    "rep": "representative",
    "internship": "intern",
    "post-implementation": "implementation",
}
# The spellings that are one word for the same word. The three left out are near
# enough to look for a job by, and not to drop one by: "go" is often no language.
_SAME_WORD = {
    short: whole
    for short, whole in _SPELLINGS.items()
    if " " not in whole and short not in {"golang", "internship", "post-implementation"}
}
# Words that say something else without their last letter: "Accounts Payable" is
# no account manager's, and a securities analyst guards nothing.
_NOT_A_PLURAL = frozenset(
    {
        *("accounts", "customs", "news", "operations", "products", "rails", "sales"),
        "securities",
    }
)

# To someone who rules out words "contract" is temporary work, and "Contracts
# Manager" is not. In the search the two are one, as employers write either.
_NOT_A_PLURAL_TO_RULE_OUT = "contracts"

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
# The kinds of engagement that a title may name on their own before its role, as
# ``one_spelling`` leaves them. It leaves "part time" two words, hence the halves.
ENGAGEMENTS = frozenset(
    {
        *("contract", "contractor", "temporary", "temp", "interim", "seasonal"),
        *("freelance", "volunteer"),
        *("part-time", "parttime", "full-time", "fulltime", "part", "full", "time"),
        *("per-diem", "per", "diem", "fixed-term", "fixed", "term"),
    }
)
SMALL_WORDS = frozenset({"a", "an", "and", "at", "for", "in", "of", "the", "to", "with"})


def _singular(word: str) -> str:
    if (
        len(word) < 4
        or word in _NOT_A_PLURAL
        or word.endswith(("ss", "us", "is", "'s", "ops"))  # "devops"
    ):
        return word
    if word.endswith("ies"):
        return f"{word[:-3]}y"
    return word[:-2] if word.endswith(("ches", "shes", "sses")) else word.removesuffix("s")


def spelled(title: str) -> tuple[str, ...]:
    """The title's words with every spelling of one thing made the same: "VP" is two words."""
    found: list[str] = []
    for word in map(_singular, words(title)):
        if found and (joined := _PAIRS.get((found[-1], word))):
            found[-1:] = joined.split()
        else:
            found.extend(map(_singular, _SPELLINGS.get(word, word).split()))
    if "intern" in found:
        found = [_WHO_WORKS_IN.get(word, word) for word in found]
    return tuple(found)


def one_spelling(text: str) -> tuple[str, ...]:
    """The text's words, each in one spelling and in the number of one, and none made another.

    "Sr." is "senior" and "Engineers" "engineer". "SDR" stays as it is: whoever
    rules out "sales" has not said that they rule out what it stands for.
    """
    found: list[str] = []
    for each in words(text):
        word = each if each == _NOT_A_PLURAL_TO_RULE_OUT else _singular(each)
        joined = _PAIRS.get((found[-1], word), " ") if found else " "
        if " " in joined:
            found.append(_SAME_WORD.get(word, word))
        else:
            found[-1] = joined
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
