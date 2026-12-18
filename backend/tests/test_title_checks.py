"""What drops a posting by its title: the person's own words, its level, its languages."""

from pathlib import Path
from typing import Any, get_args

import pytest

from job_board.profiles import Profile
from job_board.scoring.selection import drops_among
from job_board.title_filters.checks import Drop, DropKind, PostingHead, Seeker

KINDS: dict[str, DropKind] = {kind: kind for kind in get_args(DropKind.__value__)}
INVENTED_TITLES = Path(__file__).with_name("invented_titles.txt")


def seeker(
    *own_words: str,
    titles: tuple[str, ...] = ("Staff Engineer",),
    nearby: tuple[str, ...] | None = None,
    lower_level_ok: bool = False,
    skills: tuple[str, ...] | None = None,
) -> Seeker:
    document: dict[str, Any] = {"target_titles": list(titles)}
    if nearby is not None or lower_level_ok:
        document["title_range"] = {
            "nearby_titles": list(nearby or ()),
            "lower_level_ok": lower_level_ok,
        }
    if skills is not None:
        document["skills"] = {"skills": [{"name": name, "years": 3} for name in skills]}
    return Seeker(Profile.model_validate(document), own_words)


PEOPLE = {
    "ada": seeker(
        *("sales", "unity", "source", "customer", "manager", "product", "designer"),
        "machine learning",
        titles=("Staff Engineer", "Senior Software Engineer", "Backend Engineer"),
        nearby=("Product Engineer",),
        skills=("Python", "Go", "PostgreSQL"),
    ),
    "ben": seeker(
        *("data", "staff", "embedded", "qa", "lead"),
        titles=("Frontend Engineer", "Software Engineer"),
        nearby=(),
        lower_level_ok=True,
        skills=("TypeScript", "React"),
    ),
    "cleo": seeker(
        titles=("Software Engineering Intern",),
        nearby=("Junior Developer",),
        skills=("C", "Spreadsheets"),
    ),
}


def drop(person: Seeker, title: str) -> Drop | None:
    return drops_among(person, [PostingHead(1, title, "Example Co", "Remote")]).get(1)


def invented_day() -> list[tuple[str, dict[str, Drop]]]:
    day = []
    for line in INVENTED_TITLES.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        title, *verdicts = line.split(" | ")
        expected = {}
        for verdict in verdicts:
            name, rule = verdict.split(": ", 1)
            kind, word = rule.split(" ", 1)
            expected[name] = Drop(KINDS[kind], word)
        assert expected.keys() <= PEOPLE.keys()
        day.append((title, expected))
    return day


def test_the_invented_day_of_titles_is_judged_as_marked() -> None:
    day = invented_day()
    assert len(day) >= 150

    # Every mismatch at once, so a change to the rules shows all it moved.
    wrong = [
        f"{title!r} for {name}: marked {expected.get(name)}, judged {judged}"
        for title, expected in day
        for name, person in PEOPLE.items()
        if (judged := drop(person, title)) != expected.get(name)
    ]
    assert not wrong, "\n".join(wrong)


def test_a_person_with_nothing_but_a_title_loses_only_the_levels_below() -> None:
    plain = seeker()

    assert drop(plain, "Sales Manager, Java") is None
    assert drop(plain, "Junior Engineer") == Drop("level", "junior")


def test_a_level_named_in_a_target_or_nearby_title_is_wanted_and_only_that_level() -> None:
    by_target = seeker(titles=("Jr. Developer",))
    by_nearby = seeker(nearby=("Engineering Intern",))

    assert drop(by_target, "Junior Engineer") is None
    assert drop(by_target, "Engineering Trainee") == Drop("level", "trainee")
    assert drop(by_nearby, "Apprentice Engineer") is None
    assert drop(by_nearby, "Junior Engineer") == Drop("level", "junior")


def test_a_level_down_being_fine_lets_in_junior_and_not_an_internship() -> None:
    flexible = seeker(lower_level_ok=True)

    assert drop(flexible, "Junior Engineer") is None
    assert drop(flexible, "Entry-Level Engineer") is None
    assert drop(flexible, "Engineering Intern") == Drop("level", "intern")


def test_their_title_in_the_role_part_is_never_dropped_by_their_words_alone() -> None:
    person = seeker("sales", titles=("Platform Lead",), skills=("Python",))

    assert drop(person, "Sales Platform Lead") is None
    assert drop(person, "Sales Associate, Platform Lead") == Drop("word", "sales")
    assert drop(person, "Junior Sales Platform Lead") == Drop("level", "junior")
    assert drop(person, "Sales Platform Lead, Java") == Drop("language", "Java")


@pytest.mark.parametrize("skills", [None, (), ("React", "PostgreSQL", "C", "Go to market")])
def test_languages_wait_for_skills_that_name_one(skills: tuple[str, ...] | None) -> None:
    assert drop(seeker(skills=skills), "Java Engineer") is None


@pytest.mark.parametrize(
    ("skill", "title"),
    [
        ("JavaScript", "TypeScript Engineer"),
        ("TypeScript", "JavaScript Engineer"),
        ("Node.js", "JavaScript Engineer"),
        (".NET", "C# Engineer"),
        ("Golang", "Go Engineer"),
        ("Python 3 / Django", "Python Engineer"),
        ("Kotlin", "Java/Kotlin Engineer"),
    ],
)
def test_a_language_known_under_another_name_is_known(skill: str, title: str) -> None:
    assert drop(seeker(skills=(skill,)), title) is None


def test_their_word_is_named_as_they_wrote_it() -> None:
    assert drop(seeker("Sales"), "SALES Engineer") == Drop("word", "Sales")


def test_drops_are_keyed_by_posting_and_hold_only_the_dropped() -> None:
    heads = [
        PostingHead(number, title, None, None)
        for number, title in enumerate(["Sales Lead", "Staff Engineer", "Design Intern"])
    ]

    assert drops_among(seeker("sales"), heads) == {
        0: Drop("word", "sales"),
        2: Drop("level", "intern"),
    }
