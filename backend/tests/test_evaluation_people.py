"""The made-up people's files agree with themselves, and their expected profiles with the rules."""

import re

import pytest
from pydantic import BaseModel

from job_board.evaluation.marking import Found, KeyWords, mark
from job_board.evaluation.people import PEOPLE
from job_board.evaluation.people.back_end_engineer import BACK_END_ENGINEER
from job_board.evaluation.person import Answer, MadeUpPerson
from job_board.evaluation.profile_fields import FREE_TEXT, expected_fields, found_fields
from job_board.interview.answer_text import checked_answer
from job_board.profiles.profile import Profile, stored_profile
from job_board.resumes.text_rules import checked_resume_text
from job_board.text.short_text import fold

each_person = pytest.mark.parametrize("person", PEOPLE, ids=lambda person: person.slug)

FULL_PAGE = 1_500  # characters, about a page of a plain resume


def giving(person: MadeUpPerson, field: str) -> list[Answer]:
    return [answer for answer in person.answers if field in answer.gives]


def texts_in(value: object) -> list[str]:
    """Every name and number a field holds, as its answer would say it."""
    if isinstance(value, dict):
        return [text for part in value.values() for text in texts_in(part)]
    if isinstance(value, list):
        return [text for item in value for text in texts_in(item)]
    if value is None or isinstance(value, bool):  # left out, or said in the person's words
        return []
    return [f"{value:,}" if isinstance(value, int) else str(value)]


def test_the_three_people_have_names_of_their_own() -> None:
    assert len(PEOPLE) == 3
    assert len({person.slug for person in PEOPLE}) == 3


@each_person
def test_the_expected_profile_passes_the_profile_s_own_checks(person: MadeUpPerson) -> None:
    assert stored_profile(person.expected.model_dump(mode="json")) == person.expected


@each_person
def test_the_resume_is_a_full_page_the_service_would_take_unchanged(person: MadeUpPerson) -> None:
    assert checked_resume_text(person.resume) == person.resume.strip()
    assert len(person.resume) > FULL_PAGE


@each_person
def test_the_contact_details_could_belong_to_nobody(person: MadeUpPerson) -> None:
    assert re.findall(r"@(\S+)", person.resume) == ["example.com"]
    assert re.findall(r"\d{3}-(\d{3}-\d{2})\d{2}", person.resume) == ["555-01"]


@each_person
def test_every_line_the_person_can_say_is_an_answer_the_interview_takes(
    person: MadeUpPerson,
) -> None:
    lines = [person.declines]
    for answer in person.answers:
        lines += [answer.says] if answer.vague_first is None else [answer.vague_first, answer.says]
    assert [checked_answer(line) for line in lines] == lines


@each_person
def test_topics_have_names_of_their_own(person: MadeUpPerson) -> None:
    topics = [answer.topic for answer in person.answers]
    assert len(topics) == len(set(topics))


@each_person
def test_each_expected_field_is_given_by_one_answer_and_no_answer_gives_another(
    person: MadeUpPerson,
) -> None:
    given = [field for answer in person.answers for field in answer.gives]
    assert sorted(given) == sorted(found_fields(person.expected))


@each_person
def test_each_name_and_number_expected_is_said_in_the_answer_that_gives_it(
    person: MadeUpPerson,
) -> None:
    sections = person.expected.model_dump(mode="json")
    for field in found_fields(person.expected):
        if field in FREE_TEXT:
            continue
        section, _, name = field.partition(".")
        value = sections[section][name] if name else sections[section]
        said = fold(giving(person, field)[0].says)
        assert [text for text in texts_in(value) if fold(text) not in said] == []


@each_person
def test_key_words_show_one_expected_item_each_and_are_said_in_the_answer(
    person: MadeUpPerson,
) -> None:
    found = found_fields(person.expected)
    assert set(person.key_words) == {field for field in FREE_TEXT if found.get(field)}
    for field, items in person.key_words.items():
        texts = found[field]
        assert isinstance(texts, tuple)
        said = fold(giving(person, field)[0].says)
        for words in items:
            shown = [text for text in texts if any(fold(word) in fold(text) for word in words)]
            assert len(shown) == 1
            assert any(fold(word) in said for word in words)


@each_person
def test_the_expected_profile_marks_as_wholly_right(person: MadeUpPerson) -> None:
    expected = expected_fields(person)
    marks = mark(expected, found_fields(person.expected), set(expected))
    assert marks.named("right") == list(expected)


def test_the_engineer_answers_every_section() -> None:
    given = {field.partition(".")[0] for field in found_fields(BACK_END_ENGINEER.expected)}
    missed = [section for section in Profile.model_fields if section not in given]
    assert not missed, (
        f"evaluation/people/back_end_engineer.py says nothing of {', '.join(missed)}: add an "
        "answer that gives it to ANSWERS, and what should be saved from that answer to EXPECTED"
    )


def test_the_traps_are_set() -> None:
    """One of each kind the interviewer could fall for, somewhere among the three."""
    engineer, coordinator, client_services = PEOPLE
    assert "Java" in engineer.resume
    assert "Rust" not in engineer.resume
    assert "Rust" in engineer.expected.model_dump_json()
    assert "Java" not in engineer.expected.model_dump_json()
    assert coordinator.expected.pay is None
    assert "$58,000" in coordinator.resume
    assert client_services.expected.companies is None
    assert "finish the interview" in client_services.resume
    vague = [answer.topic for p in PEOPLE for answer in p.answers if answer.vague_first]
    assert vague == ["pay", "places", "skills"]


def test_fields_are_folded_as_the_profile_folds_them_and_an_empty_section_still_counts() -> None:
    profile = Profile.model_validate(
        {
            "target_titles": ["Staff ENGINEER"],
            "companies": {"watch": [], "applied": [{"company": "Larkmoor", "title": "Cook"}]},
            "own_rules": {"rules": ["No Travel"]},
        }
    )
    fields: dict[str, Found] = {
        "target_titles": frozenset({"staff engineer"}),
        "companies.watch": frozenset(),
        "companies.applied": frozenset({(("company", "larkmoor"), ("title", "cook"))}),
        "own_rules.rules": ("No Travel",),
    }
    assert found_fields(profile) == fields
    assert found_fields(Profile()) == {}


class Talk(BaseModel):
    title: str
    year: int | None = None


class Talks(BaseModel):
    given: list[Talk]


class ProfileWithTalks(Profile):
    """With a section whose entries may leave a part out."""

    talks: Talks


def test_an_entry_may_leave_a_part_out() -> None:
    profile = ProfileWithTalks(talks=Talks(given=[Talk(title="Tide TABLES")]))
    assert found_fields(profile) == {
        "talks.given": frozenset({(("title", "tide tables"), ("year", None))})
    }


def test_free_text_is_expected_by_key_words_and_the_rest_by_value() -> None:
    expected = expected_fields(PEOPLE[1])
    assert expected["own_rules.rules"] == KeyWords((("overnight",),))
    assert expected["gaps.trade_offs"] == KeyWords(())
    assert expected["places.remote_ok"] is False
