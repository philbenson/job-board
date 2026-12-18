"""Titles that employers use for one kind of work, so that looking for one finds the rest.

Each family lists the fewest words that name a title: every longer title that
holds them all belongs too, so "client services" covers "Client Services
Manager". A title that shares only a word with these is left to the person, who
can list it among their nearby titles.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Family:
    """One kind of work and the titles it goes by."""

    work: str
    titles: tuple[str, ...]


FAMILIES = (
    Family(
        "client services",
        (
            "client services",
            "client service",
            "client success",
            "client relations",
            "client relationship manager",
            "client manager",
            "client partner",
            "customer success manager",
            "customer success lead",
            "customer success specialist",
            "customer success associate",
            "customer success representative",
            "customer success coordinator",
            "customer experience manager",
            "customer relationship manager",
            "account manager",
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
            "onboarding manager",
            "onboarding specialist",
            "onboarding lead",
            "onboarding consultant",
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
            "web developer",
            "product engineer",
        ),
    ),
)
