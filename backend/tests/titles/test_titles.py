"""Reading a job title: its whole words, the part that names the role, and phrases in it."""

import pytest

from job_board.text.unseen_characters import UNSEEN
from job_board.titles.reading import contains, parts, role_part, words


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Software Engineer", ("senior", "software", "engineer")),
        ("Opportunity Manager", ("opportunity", "manager")),
        ("C++ and C# Developer", ("c++", "and", "c#", "developer")),
        ("C++17 Engineer", ("c++", "17", "engineer")),
        (".NET Developer", (".net", "developer")),
        ("C#.NET Developer", ("c#", ".net", "developer")),
        ("Engineer (.NET, Node.js)", ("engineer", ".net", "node.js")),
        ("Go-to-Market Lead", ("go-to-market", "lead")),
        ("Go\u2011to\u2011Market Lead", ("go-to-market", "lead")),  # non-breaking hyphens
        ("Python/Java Engineer", ("python", "java", "engineer")),
        ("Jr. Engineer", ("jr", "engineer")),
        ("Engineer - Payments", ("engineer", "payments")),
        ("Engineer--Payments", ("engineer", "payments")),
        ("Senior+ Engineer #2", ("senior", "engineer", "2")),
        ("Driver\u2019s Aide", ("driver's", "aide")),
        ("R&D Engineer", ("r", "d", "engineer")),
        ("snake_case", ("snake", "case")),
        ("Engi\u00adneer", ("engineer",)),  # a soft hyphen shows nothing
        ("\U0001f3f3\ufe0f Pilot", ("pilot",)),  # an emoji's own mark is no word
        ("Postgre\u200bSQL Engineer", ("postgresql", "engineer")),  # a zero-width space
        ("Engi\u034fneer", ("engineer",)),  # a mark that joins, and shows nothing
        ("\u3164 Engineer\u115f \u2800", ("engineer",)),  # blank letters, and a blank of braille
        ("", ()),
        ("-- / ++ ##", ()),
    ],
)
def test_words_are_whole_and_folded(title: str, expected: tuple[str, ...]) -> None:
    assert words(title) == expected


def test_letters_beyond_ascii_fold_however_they_were_typed() -> None:
    assert words("CAFE\u0301 Manager") == words("café manager") == ("cafe", "manager")
    assert words("Ingénieur logiciel") == words("Ingenieur logiciel")
    assert words("STRASSE") == words("Straße")
    # A vowel sign is part of its word, though it is a mark and not a letter.
    assert words("हिन्दी Editor") == ("हिन्दी", "editor")
    assert words("Русский Editor") == ("русский", "editor")  # й is a letter of its own


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Senior Fullstack Engineer, Customer Context", "Senior Fullstack Engineer"),
        ("Engineer - Growth", "Engineer"),
        ("Engineer- Growth", "Engineer"),
        ("Engineer -Growth", "Engineer"),
        ("Engineer \u2013 Growth", "Engineer"),
        ("Engineer\u2014Growth", "Engineer"),
        ("Engineer: Growth", "Engineer"),
        ("Engineer (Growth)", "Engineer"),
        ("Engineer [Growth]", "Engineer"),
        ("Platform Engineer | Sales Tools", "Platform Engineer"),
        ("Platform Engineer|Sales Tools", "Platform Engineer"),
        ("[Remote] | Engineer", "Engineer"),
        ("Engineer; Sales", "Engineer"),
        ("Engineer @ Sales Hub", "Engineer"),
        ("Engineer \u00b7 Sales", "Engineer"),
        ("Engineer \u2022 Sales Platform", "Engineer"),
        ("Engineer \u2015 Sales", "Engineer"),
        # The wide signs of Japanese and Chinese boards.
        ("Engineer\uff08Sales Platform\uff09", "Engineer"),
        ("Engineer\uff3bSales Platform\uff3d", "Engineer"),
        ("Engineer\uff0cSales", "Engineer"),
        ("Engineer\uff1aSales", "Engineer"),
        ("Engineer\uff1bSales", "Engineer"),
        ("Engineer\uff5cSales", "Engineer"),
        ("\uff08Remote\uff09Engineer", "Engineer"),
        ("\u2022 Engineer", "Engineer"),
        # An ampersand written for a web page ends nothing, nor does a Catalan word's own dot.
        ("R&amp;D Engineer; Sales", "R&amp;D Engineer"),
        ("Enginyer col\u00b7laborador, Vendes", "Enginyer col\u00b7laborador"),
        ("Full-Stack Engineer", "Full-Stack Engineer"),
        ("Front- and Back-End Engineer", "Front- and Back-End Engineer"),
        ("Backend/Platform Engineer", "Backend/Platform Engineer"),
        ("[Remote] Engineer", "Engineer"),
        ("(Contract) Engineer, Growth", "Engineer"),
        ("[Remote] (Contract) - Engineer - Growth", "Engineer"),
        ("[Remote (US)] Engineer", "Engineer"),
        ("(Remote (US)) Engineer", "Engineer"),
        # With nothing else to read, what is there stands.
        ("(Contract Engineer", "Contract Engineer"),
        ("[Software Engineer]", "Software Engineer"),
        ("(" * 400 + "Engineer" + ")" * 400, "Engineer"),  # any depth
        ("  Engineer  ", "Engineer"),
        ("", ""),
    ],
)
def test_the_role_part_ends_where_the_team_or_place_begins(title: str, expected: str) -> None:
    assert role_part(title) == expected


def test_the_parts_of_a_title_are_what_stands_between_its_signs() -> None:
    assert [
        part.strip() for part in parts("[NYC] ICU - Front- and Back-End Nurse, Nights (II)")
    ] == [*("NYC", "ICU", "Front- and Back-End Nurse", "Nights", "II")]
    assert parts("(,)") == []


@pytest.mark.parametrize(
    ("title", "phrase", "expected"),
    [
        ("Data Source Engineer", "source", True),
        ("Data Resource Engineer", "source", False),
        ("Opportunity Engineer", "unity", False),
        ("Senior Data Engineer", "data engineer", True),
        ("Data Platform Engineer", "data engineer", False),
        ("Engineer, Data", "data engineer", False),
        ("Data", "data engineer", False),
        ("C++ Engineer", "c", False),
        ("Anything", "!", False),  # a phrase with no words is in no title
    ],
)
def test_a_phrase_is_found_as_consecutive_whole_words(
    title: str, phrase: str, expected: bool
) -> None:
    assert contains(words(title), words(phrase)) is expected


def test_no_reading_goes_past_the_first_characters_of_a_title() -> None:
    title = "Engineer " * 500 + "- Intern"
    read = " ".join(["Engineer"] * 55)  # and half a word: 500 characters

    assert words(title) == words(f"{read} Engin")
    assert role_part(title) == f"{read} Engin"
    assert parts(title) == [f"{read} Engin"]


def test_the_unseen_characters_are_none_that_a_person_sees() -> None:
    # A sign that shows, a space and an accent are not among them.
    assert UNSEEN.isdisjoint("a1 .-\t\n\u00a0\u0301\u3000\u0600\U0001f3f3")
    assert not any(character.isspace() for character in UNSEEN)
    # An end of a range mistyped by one shows here.
    assert len(UNSEEN) == 4175
