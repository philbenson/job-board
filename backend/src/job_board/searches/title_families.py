"""Titles that employers use for one kind of work, so that looking for one finds the rest.

Each family lists the fewest words that name a title: every longer title that
holds them all belongs too, so "client services" covers "Client Services
Manager". A title that shares only a word with these is left to the person, who
can list it among their nearby titles.

Left out on purpose, as other work: customer support from client services, and
machine learning, data, sales and support engineers from software engineering.
Such a title is found all the same where it holds every word of a listed one, as
"Sales Engineer, Platform" and "Firmware Engineer, C++" do.
"""

from dataclasses import dataclass

from job_board.title_filters.languages import FRAMEWORKS, SPELLINGS

# Languages of other trades, consulting on SAP and control engineering, and a
# framework that is a season: "Mechanical Engineer, Spring 2027".
_OTHER_WORDS = frozenset({"abap", "matlab", "spring"})
# "Rust Engineer", "React Developer": software work named by what it is written in.
_NAMED_BY_A_TOOL = tuple(
    f"{tool} {role}"
    for tool in (*SPELLINGS, *FRAMEWORKS)
    if tool not in _OTHER_WORDS
    for role in ("engineer", "developer")
)


@dataclass(frozen=True)
class Family:
    """One kind of work and the titles it goes by."""

    work: str
    titles: tuple[str, ...]
    # Words that name this work when a title says nothing beside them but a
    # level, as "Staff Engineer" does. Alone, such a word is every kind of it.
    with_a_level: tuple[str, ...] = ()


FAMILIES = (
    Family(
        "client services",
        (
            "client services",
            "client success",
            "client relations",
            "client relationship manager",
            "client manager",
            "client partner",
            "customer success",
            "customer experience manager",
            "customer experience associate",
            "customer experience specialist",
            "customer experience lead",
            "customer experience representative",
            "customer relationship manager",
            "account manager",
            "account management",
            "account coordinator",
            "engagement manager",
        ),
    ),
    Family(
        "operations coordination",
        (
            "operations coordinator",
            "operations associate",
            "operations specialist",
            "operations assistant",
            "operations administrator",
            "program coordinator",
            "project coordinator",
            "administrative coordinator",
            "office coordinator",
        ),
    ),
    Family(
        "implementation",
        (
            "implementation manager",
            "implementation specialist",
            "implementation consultant",
            "implementation associate",
            "implementation coordinator",
            "implementation lead",
            "implementation analyst",
            "implementation engineer",
            "onboarding manager",
            "onboarding specialist",
            "onboarding lead",
            "onboarding consultant",
            "onboarding coordinator",
            "onboarding associate",
        ),
    ),
    Family(
        "software engineering",
        (
            "software engineer",
            "software developer",
            "backend engineer",
            "backend developer",
            "fullstack engineer",
            "fullstack developer",
            "frontend engineer",
            "frontend developer",
            "web engineer",
            "web developer",
            "mobile engineer",
            "mobile developer",
            "ios engineer",
            "ios developer",
            "android engineer",
            "android developer",
            "product engineer",
            "platform engineer",
            "infrastructure engineer",
            "cloud engineer",
            "site reliability engineer",
            "forward deployed engineer",
            "member of technical staff",
            *_NAMED_BY_A_TOOL,
        ),
        with_a_level=("engineer", "developer"),
    ),
)
