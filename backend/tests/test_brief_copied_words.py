"""Whether the words a brief says it copied from a resume or a profile are there."""

import pytest

from job_board.briefs.copied_words import OwnWords, Source, skill_lines
from job_board.profiles.profile import Profile
from job_board.profiles.sections import (
    Companies,
    DealBreakers,
    Gaps,
    Office,
    OwnRules,
    Pay,
    Places,
    Skill,
    Skills,
    TitleRange,
)

RESUME = (
    "Mara Quill, mara@example.com\n"
    "Led a team of eight at Quillfeather\u2019s harbour office,\n"
    "saving $3.5M a year \u2014 and 12,000 hours.\n"
    "Wrote C++ and JavaScript; r\u00e9sum\u00e9 tools in ASP.NET, 2019\u20132021"
)
WHOLE = Profile(
    target_titles=["Staff Engineer"],
    title_range=TitleRange(nearby_titles=["Platform Lead"], lower_level_ok=False),
    places=Places(
        remote_ok=False,
        offices=[Office(city="Mill Cove", days_a_week=2)],
        states=["ME"],
        will_relocate=False,
        relocate_for=["Tidewater Works"],
    ),
    pay=Pay(floor_usd=150_000, ask_usd=180_000),
    skills=Skills(skills=[Skill(name="Go", years=6), Skill(name="Terraform", years=0)]),
    gaps=Gaps(apply_with=["Kubernetes"], trade_offs=["A shorter title"]),
    deal_breakers=DealBreakers(industries=["Gambling"], company_sizes=[], no_agencies=True),
    companies=Companies(watch=["Quillfeather"], applied=[]),
    own_rules=OwnRules(rules=["Nothing that needs Rust on call", "I have never managed people"]),
)


def copied_from(words: str, resume: str, skills: str) -> Source | None:
    return OwnWords(resume=resume, skills=skills).source_of(words)


@pytest.mark.parametrize(
    "words",
    [
        "Led a team of eight",
        "led a TEAM of eight",
        "Quillfeather's harbour office, saving $3.5M a year - and 12,000 hours",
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
        "C+",
        "$35M",
        "5M a year",
        "$3",
        "000 hours",
        "2,000 hours",
        "12",
        "team of eigh",
        "",
        "Led a team \u2026 at Quillfeather",
        " \u2026 ",
        "**",
    ],
)
def test_words_that_are_not_there_are_not_found(words: str) -> None:
    assert copied_from(words, RESUME, "") is None


@pytest.mark.parametrize(
    "around",
    [
        '"{}."',
        "\u2022 {}\u2026",
        "\u2026{}\u2026",
        "\u00ab\u00a0{}\u00a0\u00bb",
        "\u2039{}\u203a",
        "\u300c{}\u300d",
        "\uff02{}\uff02",
        "\u25a0 {}",
        "\uf0b7 {}",  # a bullet as the font Symbol draws it
        "\u2192 {}",
        "_{}_",
        "**{}**",
        "# {}",
        "+ {}",
        "- {} -",
        "({}),",
    ],
)
def test_what_a_model_puts_around_the_words_is_left_out(around: str) -> None:
    resume = "Led a team of eight\n.NET, C++\n$3.5M saved, 40% faster"
    for words in ("Led a team of eight", ".NET", "C++", "$3.5M", "40%"):
        assert copied_from(around.format(words), resume, "") == "resume", words


@pytest.mark.parametrize(
    ("words", "resume"),
    [
        (".NET", "Net profit up"),
        ("$3", "3 years"),
        ("40%", "40 cranes"),
        ("C#", "C, Fortran"),
    ],
)
def test_a_sign_that_is_part_of_a_word_is_asked_for_with_it(words: str, resume: str) -> None:
    assert copied_from(words, resume, "") is None


@pytest.mark.parametrize(
    ("words", "resume"),
    [
        ("Mara O'Shea", "Mara O\u02bcShea"),
        ("Mara O\u02bcShea", "Mara O\u2019Shea"),
        ("eight \u2014 saving time", "Led a team of eight\u2014saving time"),
        ("team of eight", "Led a team of eight\u2014saving time"),
        ("Led a team", "-Led a team"),  # a bullet with no space after it
        ("Led a team", "+Led a team"),
        ("Led a team", "Go -Led a team- Rust"),
        ("Wrote Go", "Wrote Go - and Rust"),
        ("Wrote Go", "Wrote Go \u2013 and Rust"),
        ("Go", "Go/Rust"),
        ("Go", "Ran the go-to-market plan, in Go"),
        ("Led a team", "In 2019.Led a team"),
        ("Led a team. Shipped it", "\u2022 Led a team\n\u2022 Shipped it"),
        ("Led a team; shipped it", "Led a team, shipped it"),
        ("Led a team Shipped it", "\u2022 Led a team\n\u2022 Shipped it"),
        ("Led a team \u2022 Shipped it", "\u25aa Led a team\n\u25aa Shipped it"),
        ("Led a team\u00b7Shipped it", "-Led a team\n-Shipped it"),
    ],
)
def test_the_marks_a_resume_is_laid_out_with_hide_no_words(words: str, resume: str) -> None:
    assert copied_from(words, resume, "") == "resume"


@pytest.mark.parametrize(
    ("words", "resume"),
    [
        ("experience with Go", "I have experi-\nence with Go"),
        ("experience with Go", "I have experi\u00ad\nence with Go"),
        ("experience with Go", "I have experi\u2010\n   ence with Go"),
        ("full-stack engineer", "Worked as a full-\nstack engineer"),
        ("scaled the platform to five regions", "\u2022 Scaled the plat-\nform to five regions"),
        ("harbour office, 2019\u20132021", "The harbour office, 2019\u2013\n2021"),
        ("full-stack development of cranes", "Did full-\nstack develop-\nment of cranes"),
        (
            "cross-functional teams through migrations of data",
            "Led cross-\nfunctional teams through migra-\ntions of data",
        ),
        ("front and back-end development", "Did front-\nand back-\nend develop-\nment"),
    ],
)
def test_words_broken_over_a_line_with_a_hyphen_are_found(words: str, resume: str) -> None:
    assert copied_from(words, resume, "") == "resume"
    assert copied_from(words, "", resume) is None  # only a resume's text was laid out in lines


def test_two_numbers_on_two_lines_are_never_read_as_one() -> None:
    assert copied_from("35 cranes", "Ran 3-\n5 cranes", "") is None
    assert copied_from("full-stack for 35 cranes", "Did full-\nstack for 3-\n5 cranes", "") is None


def test_a_number_and_a_word_of_a_script_without_spaces_are_joined_over_a_break() -> None:
    assert copied_from("第2期の開発", "第2-\n期の開発を担当", "") == "resume"


def test_half_a_word_is_not_found_because_another_word_was_broken() -> None:
    assert copied_from("stack develop", "Did full-\nstack development", "") is None
    assert copied_from("fullstack develop", "Did full-\nstack development", "") is None
    assert copied_from("a-b", "The ba-\nb and a-\nbc", "") is None


@pytest.mark.parametrize(
    ("words", "resume"),
    [
        ("負責後端開發", "我在公司負責後端開發工作"),
        ("ひらがな", "このひらがなを"),
        ("バックエンド開発", "主にバックエンド開発を担当"),
        ("พัฒนาระบบ", "ผมพัฒนาระบบหลังบ้าน"),
        ("ພັດທະນາ", "ຂ້ອຍພັດທະນາລະບົບ"),
        ("អភិវឌ្ឍ", "ខ្ញុំអភិវឌ្ឍប្រព័ន្ធ"),
        ("ကွန်ပျူတာ", "ကျမကွန်ပျူတာသုံးသည်"),
        # A particle is written onto the end of a word in Korean.
        ("백엔드 개발", "주로 백엔드 개발을 담당"),
        ("Go", "주로 Go를 사용"),
        ("Go", "主にGoを使用"),
        # A line ends anywhere in a script without spaces.
        ("後端開發", "負責後端\n開發工作"),
    ],
    ids=[
        "han",
        "hiragana",
        "katakana",
        "thai",
        "lao",
        "khmer",
        "myanmar",
        "hangul",
        "latin before hangul",
        "latin within kana",
        "han over two lines",
    ],
)
def test_words_from_inside_a_sentence_without_spaces_are_found(words: str, resume: str) -> None:
    assert copied_from(words, resume, "") == "resume"


@pytest.mark.parametrize(
    ("words", "resume"),
    [
        ("발자", "개발자"),  # the end of a longer word in Korean
        ("개바", "개발"),  # half of a syllable of it
        ("6年", "16年"),
        ("かい", "がい"),  # another sound, though only a mark tells them apart
        ("กิน", "กัน"),
    ],
)
def test_part_of_a_word_or_another_word_is_not_found_in_those_scripts(
    words: str, resume: str
) -> None:
    assert copied_from(words, resume, "") is None


@pytest.mark.parametrize(
    ("words", "resume"),
    [
        ("Go", "Ran the go-to-market plan"),
        ("market", "Ran the go-to-market plan"),
        ("React", "Built React-Native apps"),
        ("React", "Built React\u2011Native apps"),
        ("R", "R&D lead"),
        ("D", "R&D lead"),
        ("C", "C-level advisor"),
        ("snake", "Kept snake_case names"),
        # A range is read as one: "2" of "1-2 years" would say more than the person does.
        ("2 years of Go", "1-2 years of Go"),
        ("2019", "Quillfeather, 2019-2021"),
        ("2019", "Quillfeather, 2019\u20132021"),
    ],
)
def test_part_of_a_word_a_mark_joins_to_another_is_not_found(words: str, resume: str) -> None:
    assert copied_from(words, resume, "") is None


@pytest.mark.parametrize("words", ["the", "a", "A", '"The"', "of the", "and", "with a"])
def test_words_that_say_nothing_alone_are_nothing_to_rest_on(words: str) -> None:
    resume = "The lead of the team, and a mentor with a plan"
    assert copied_from(words, resume, "") is None


@pytest.mark.parametrize("words", ["A+", "IT", "lead of the team"])
def test_a_name_that_looks_like_one_of_them_is_still_found(words: str) -> None:
    assert copied_from(words, "CompTIA A+, IT support, lead of the team", "") == "resume"


def test_the_resume_is_looked_in_before_the_profile() -> None:
    assert copied_from("Harbour", RESUME, "- Harbour cranes, 2 years") == "resume"
    assert copied_from("Harbour cranes", RESUME, "- Harbour cranes, 2 years") == "profile"


def test_of_the_profile_a_fit_may_rest_on_the_skills_alone() -> None:
    skills = skill_lines(WHOLE)

    for words in ("Go", "Go, 6 years", "Terraform, under a year"):
        assert copied_from(words, "", skills) == "profile", words
    # Each is in the profile the model reads: a heading, what they look for, lack or refuse.
    for words in (
        "Skills they bring",
        "Staff Engineer",
        "Platform Lead",
        "fully remote role",
        "move for a role",
        "Mill Cove",
        "Tidewater Works",
        "The lowest they would take: $150,000",
        "Kubernetes",
        "A shorter title",
        "Gambling",
        "Quillfeather",
        "Rust",
        "managed people",
    ):
        assert copied_from(words, "", skills) is None, words
    assert skill_lines(Profile(target_titles=["Staff Engineer"])) == ""
