"""Whether the words a brief says it copied from a resume or a profile are there."""

import pytest

from job_board.briefs.copied_words import copied_from, own_lines
from job_board.profile_sections import DealBreakers, Gaps, Skill, Skills
from job_board.profiles import Profile

RESUME = (
    "Mara Quill, mara@example.com\n"
    "Led a team of eight at Quillfeather\u2019s harbour office,\n"
    "saving $3.5M a year \u2014 and 12,000 hours.\n"
    "Wrote C++ and JavaScript; r\u00e9sum\u00e9 tools in ASP.NET, 2019\u20132021"
)
PROFILE = Profile(
    target_titles=["Harbour Engineer"],
    skills=Skills(skills=[Skill(name="Go", years=6), Skill(name="Terraform", years=0)]),
    gaps=Gaps(apply_with=["Kubernetes"], trade_offs=["A shorter title"]),
    deal_breakers=DealBreakers(industries=["Gambling"], company_sizes=[], no_agencies=True),
)


@pytest.mark.parametrize(
    "words",
    [
        "Led a team of eight",
        "led a TEAM of eight",
        "Quillfeather's harbour office, saving $3.5M a year - and 12,000 hours",
        '"Led a team of eight."',
        "\u2022 Led a team of eight\u2026",
        "resume tools",
        "Led a te\u00adam of\u00a0eight",
        "C++",
        "ASP.NET",
        "2019-2021",
        "12,000 hours",
    ],
)
def test_words_that_are_there_are_found_however_they_are_written(words: str) -> None:
    assert copied_from(words, RESUME, "") == "resume"


@pytest.mark.parametrize(
    "words",
    [
        "Led a team of nine",
        "Led a team at Quillfeather",  # words left out of the middle
        "Java",  # only within JavaScript
        "C",
        "$35M",
        "5M a year",
        "$3",
        "000 hours",
        "2,000 hours",
        "12",
        "team of eigh",
        "",
        " \u2026 ",
    ],
)
def test_words_that_are_not_there_are_not_found(words: str) -> None:
    assert copied_from(words, RESUME, "") is None


def test_the_resume_is_looked_in_before_the_profile() -> None:
    assert copied_from("Harbour", RESUME, "- Harbour Engineer") == "resume"
    assert copied_from("Harbour Engineer", RESUME, "- Harbour Engineer") == "profile"


def test_no_fit_rests_on_a_heading_or_on_what_the_profile_says_they_lack_or_refuse() -> None:
    own = own_lines(PROFILE)

    assert copied_from("Harbour Engineer", "", own) == "profile"
    assert copied_from("Go, 6 years", "", own) == "profile"
    for words in ("Skills they bring", "Kubernetes", "A shorter title", "Gambling"):
        assert copied_from(words, "", own) is None, words
