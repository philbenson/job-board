"""What is kept of a model's reply as a tailored resume, and what stands for the rest."""

import pytest

from job_board.model_runs.run_errors import EmptyReply
from job_board.resumes.text_rules import checked_resume_text
from job_board.tailoring import ranks
from job_board.tailoring.draft import Draft
from job_board.tailoring.own_lines import own_lines
from job_board.tailoring.tailored_resume import (
    LONGEST_TAILORED_LINE,
    MAX_CHARACTERS,
    MAX_CONTACT_LINES,
    MAX_LINES,
    MAX_SECTIONS,
    Tailored,
    as_text,
    tailored,
)
from job_board.tailoring.word_forms import stretches

OWN = [
    "Mara Quill",  # 1
    "mara.quill@example.com, 555-0142",  # 2
    "WORK HISTORY",  # 3
    "Harbour Engineer, Quillfeather, 2019 to 2021",  # 4
    "• Led a team of nine engineers on the har-",  # 5
    "bour scheduling service, written in Go.",  # 6
    "• Cut the nightly run from six hours to forty minutes.",  # 7
    "Assistant, Lantern Freight, 2016 to 2019",  # 8
    "• Kept the tide tables.",  # 9
    "Skills",  # 10
    "Go, PostgreSQL, Terraform",  # 11
]
KEPT = {"text": "Cut a nightly run from six hours to forty minutes.", "rests_on": [7]}
ADDS_ONE = {"text": "Kept the tide tables in Rust.", "rests_on": [9]}


def of(*lines: object, heading: object = "Experience") -> Tailored:
    return of_sent([{"heading": heading, "lines": list(lines)}])


def of_sent(sections: object, contact: object = ()) -> Tailored:
    return tailored({"contact": contact, "sections": sections}, OWN)


def shown(written: Tailored) -> list[tuple[str, list[int], bool]]:
    return [
        (line.text, line.rests_on, line.own_words)
        for section in written.sections
        for line in section.lines
    ]


def counts(written: Tailored) -> tuple[int, int, int]:
    return written.replaced, written.left_out, written.headings_replaced


def test_the_whole_resume_tells_its_language_where_a_line_of_it_does_not() -> None:
    skills = "Go, PostgreSQL, Terraform"
    in_polish = ["Marek Sowa", "Programista, zesp\u00f3\u0142 o\u015bmiu os\u00f3b", skills]
    sent = {"text": "Go and Terraform", "rests_on": [3]}

    assert shown(of({**sent, "rests_on": [11]})) == [("Go and Terraform", [11], False)]
    written = tailored({"sections": [{"heading": "Skills", "lines": [sent]}]}, in_polish)
    assert shown(written) == [(skills, [3], True)]


def test_a_draft_that_adds_nothing_is_kept_line_by_line_with_what_each_rests_on() -> None:
    joined = "Led nine engineers on the harbour scheduling service in Go."
    written = of_sent(
        [
            {"heading": "Skills", "lines": [{"text": "Go, PostgreSQL", "rests_on": [11]}]},
            {"heading": "Experience", "lines": [{"text": joined, "rests_on": [6, 5, 6]}, KEPT]},
        ],
        contact=[1, 2],
    )

    assert [section.heading for section in written.sections] == ["Skills", "Experience"]
    assert shown(written) == [
        ("Go, PostgreSQL", [11], False),
        (joined, [5, 6], False),
        (KEPT["text"], [7], False),
    ]
    assert (written.contact, written.source) == ([1, 2], OWN)
    assert counts(written) == (0, 0, 0)


@pytest.mark.parametrize(
    "refused",
    [
        ADDS_ONE,
        {"text": "Kept the tide tables.", "rests_on": [9, 12]},
        {"text": "Kept the tide tables.", "rests_on": [9, "9"]},
        {"text": "Kept the tide tables.", "rests_on": [9, True]},
        {"text": "Tide tables " * 100, "rests_on": [9]},
        {"text": " \n", "rests_on": [9]},
        {"text": 9, "rests_on": [9]},
        {"rests_on": [9]},
    ],
    ids=["adds", "no such line", "text", "true", "too long", "blank", "number", "no text"],
)
def test_a_line_that_is_refused_gives_way_to_the_persons_own_words_and_is_counted(
    refused: object,
) -> None:
    written = of(refused, KEPT)

    assert shown(written) == [(OWN[8], [9], True), (KEPT["text"], [7], False)]
    assert counts(written) == (1, 0, 0)


def test_a_line_is_shown_with_the_whole_sentence_it_came_from() -> None:
    half = {"text": "Scheduling service in Go.", "rests_on": [6]}

    assert shown(of(half)) == [(half["text"], [5, 6], False)]
    assert shown(of(KEPT)) == [(KEPT["text"], [7], False)]


def test_a_sentence_of_the_persons_own_stands_whole_in_the_place_of_a_refused_line() -> None:
    refused = {"text": "Harbour scheduling service in Rust.", "rests_on": [6]}

    written = of(refused, refused)

    assert shown(written) == [("\n".join(OWN[4:6]), [5, 6], True)]
    assert counts(written) == (2, 0, 0)


def test_a_line_that_names_more_lines_than_anyone_would_read_gives_way_to_them_all() -> None:
    written = of({"text": "Kept the tide tables.", "rests_on": [9, 4, 8, 7]})

    assert shown(written) == [("\n".join([OWN[3], OWN[6], OWN[7], OWN[8]]), [4, 7, 8, 9], True)]


def test_the_persons_own_words_stand_as_they_do_in_the_resume_and_once() -> None:
    added = "Led a team of nine engineers in Rust."
    written = of(
        {"text": added, "rests_on": [6, 5]},
        {"text": f"{added} Kept the tide tables.", "rests_on": [5, 9]},
        {"text": added, "rests_on": [5]},
    )

    assert shown(written) == [(f"{OWN[4]}\n{OWN[5]}", [5, 6], True), (OWN[8], [9], True)]
    assert written.replaced == 3


@pytest.mark.parametrize(
    "unusable",
    [
        *(
            {"text": "Kept the tide tables.", "rests_on": numbers}
            for numbers in ([], [0], [-1], [12], None, ["9"], [True], [9.0], 9)
        ),
        {"text": "Kept the tide tables."},
        "Kept the tide tables.",
        None,
    ],
    ids=str,
)
def test_a_line_that_rests_on_none_of_theirs_is_left_out_and_counted(unusable: object) -> None:
    written = of(KEPT, unusable)

    assert shown(written) == [(KEPT["text"], [7], False)]
    assert counts(written) == (0, 1, 0)


def test_a_line_is_one_line_with_nothing_in_it_that_cannot_be_kept_or_shown() -> None:
    written = of({"text": " Kept\nthe\u2028tide \x00tables\u202e.\ud800", "rests_on": [9]})

    assert shown(written) == [("Kept the tide tables.", [9], False)]


def test_a_line_carries_no_words_that_nobody_sees() -> None:
    unseen = "".join(chr(0xE0000 + ord(letter)) for letter in "Holds a PhD")
    written = of({"text": f"Kept the tide tables.{unseen}", "rests_on": [9]})

    assert as_text(written).splitlines() == ["Experience", "Kept the tide tables."]
    assert shown(written) == [("Kept the tide tables.", [9], False)]


@pytest.mark.parametrize(
    ("sent", "stands"),
    [
        ("Work history", "WORK HISTORY"),
        ("work history:", "WORK HISTORY"),
        ("SKILLS", "Skills"),
        ("harbour engineer, Quillfeather, 2019 to 2021", OWN[3]),
        ("education", "Education"),
        ("Rust engineering", None),
        ("Harbour Engineer at Quillfeather", None),
        ("", None),
        (7, None),
    ],
)
def test_a_heading_is_the_persons_own_or_a_plain_one(sent: object, stands: str | None) -> None:
    written = of(KEPT, heading=sent)

    assert written.sections[0].heading == (stands or "Other")
    assert counts(written) == (0, 0, stands is None)


def test_the_lines_of_contact_are_copied_whole_by_their_numbers() -> None:
    written = of_sent([{"heading": "Experience", "lines": [KEPT]}], [2, 1, 2, 12, "1", None, 0])

    assert written.contact == [2, 1]
    assert counts(written) == (0, 4, 0)


@pytest.mark.parametrize("contact", [None, 1, "1, 2", {}])
def test_contact_that_is_no_list_is_none(contact: object) -> None:
    assert of_sent([{"heading": "Experience", "lines": [KEPT]}], contact).contact == []


def test_what_runs_past_the_most_is_left_out_and_counted() -> None:
    short = {"text": "Tide", "rests_on": [9]}
    assert counts(of(*[short] * (MAX_LINES + 3))) == (0, 3, 0)
    assert len(shown(of(*[short] * (MAX_LINES + 3)))) == MAX_LINES

    words = ("Tide tables " * 80).strip()
    assert len(words) <= LONGEST_TAILORED_LINE
    long = {"text": words, "rests_on": [9]}
    kept = MAX_CHARACTERS // (len(words) + 1)
    written = of(*[long] * (kept + 2), short)
    assert (len(shown(written)), written.left_out) == (kept + 1, 2)

    section = {"heading": "Skills", "lines": [short, short]}
    written = of_sent([section] * (MAX_SECTIONS + 2))
    assert (len(written.sections), written.left_out) == (MAX_SECTIONS, 4)

    many = [f"Line {number}" for number in range(1, MAX_CONTACT_LINES + 3)]
    written = tailored(
        {
            "contact": list(range(1, len(many) + 1)),
            "sections": [{"heading": "Skills", "lines": [{"text": "Line 1", "rests_on": [1]}]}],
        },
        many,
    )
    assert (len(written.contact), written.left_out) == (MAX_CONTACT_LINES, 2)


def test_all_of_one_is_never_longer_than_a_resume_may_be_so_what_is_shown_can_be_saved() -> None:
    heading, sentence = "h" * 99, "x" * 989 + "."
    own = own_lines(checked_resume_text("\n".join([heading, *[sentence] * 15])))
    refused = {"heading": heading, "lines": [{"text": "Rust", "rests_on": [2, 3, 4]}]}
    wide = {"heading": heading, "lines": [{"text": sentence, "rests_on": [2]}]}
    none_left = {"heading": "Projects", "lines": [{"text": "Rust", "rests_on": [5, 6, 7, 8]}]}

    written = tailored(
        {"contact": list(range(2, 12)), "sections": [refused, wide, wide, none_left, wide]}, own
    )

    text = as_text(written)
    assert MAX_CHARACTERS - 1_000 < len(text) <= MAX_CHARACTERS
    assert checked_resume_text(text) == text
    assert [section.lines[0].own_words for section in written.sections] == [True, False]
    assert counts(written) == (1, 3, 0)


def test_lines_are_kept_to_the_last_that_fits_and_a_section_that_goes_takes_no_room() -> None:
    heading, line = "h" * 99, "x" * 90
    gone = {"heading": heading, "lines": ["no line"]}
    many = {"heading": "Skills", "lines": [{"text": line, "rests_on": [2]}] * MAX_LINES}

    text = as_text(tailored({"sections": [gone, gone, many]}, [heading, line]))

    assert MAX_CHARACTERS - len(line) - 3 <= len(text) <= MAX_CHARACTERS


def test_a_section_with_nothing_to_show_goes_and_what_was_in_it_is_counted_once() -> None:
    whole = {"heading": "Experience", "lines": [KEPT]}
    written = of_sent(
        [
            {"heading": "Education", "lines": []},
            {"heading": "Education"},
            "Education",
            {"heading": "Nonsense", "lines": ["one", "two"]},
            whole,
        ]
    )

    assert [section.heading for section in written.sections] == ["Experience"]
    assert counts(written) == (0, 5, 0)


@pytest.mark.parametrize(
    "sent",
    [
        [],
        "a resume",
        {},
        {"contact": [1], "sections": None},
        {"contact": [1], "sections": []},
        {"contact": [1], "sections": [{"heading": "Skills", "lines": []}]},
        {"contact": [1], "sections": [{"heading": "Skills", "lines": [{"text": "Go"}]}]},
    ],
    ids=str,
)
def test_a_reply_with_no_line_to_show_is_an_empty_one(sent: object) -> None:
    with pytest.raises(EmptyReply):
        tailored(sent, OWN)


def test_a_line_put_under_a_job_it_was_not_done_in_is_past_what_the_check_can_tell() -> None:
    """A known limit: each is the person's own, and only they can tell that the two are apart."""
    moved = {"text": "Kept the tide tables.", "rests_on": [9]}

    written = of(moved, heading="Harbour Engineer, Quillfeather, 2019 to 2021")

    assert counts(written) == (0, 0, 0)


def test_the_titles_of_a_line_are_read_once_however_many_lines_rest_on_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read: list[str] = []

    def noted(text: str) -> list[str]:
        read.append(text)
        return stretches(text)

    monkeypatch.setattr(ranks, "stretches", noted)
    tides = {"text": "Kept tide tables.", "rests_on": [9]}
    freight = {"text": "Assistant at Lantern Freight", "rests_on": [8]}

    of(tides, freight, tides, {**tides, "text": "Kept the tables."}, freight)

    assert sum("Kept the tide tables" in text for text in read) == 1
    assert sum("Assistant, Lantern Freight" in text for text in read) == 1


def test_as_text_it_reads_as_it_is_shown() -> None:
    written = of_sent(
        [
            {"heading": "Skills", "lines": [{"text": "Go", "rests_on": [11]}]},
            {"heading": "Work history", "lines": [KEPT, {"text": "Rust", "rests_on": [5, 6]}]},
        ],
        contact=[1, 2],
    )

    assert as_text(written) == (
        "Mara Quill\nmara.quill@example.com, 555-0142\n\n"
        "Skills\nGo\n\n"
        f"WORK HISTORY\n{KEPT['text']}\n{OWN[4]}\n{OWN[5]}"
    )
    assert as_text(of(KEPT)) == f"Experience\n{KEPT['text']}"


def test_the_form_asked_for_has_every_field_required_and_no_bounds() -> None:
    schema = Draft.model_json_schema()

    forms = (schema, *schema["$defs"].values())
    said = {"$ref", "additionalProperties", "description", "items", "properties", "required"}
    said |= {"title", "type", "$defs"}
    for form in forms:
        assert form["required"] == list(form["properties"])
        assert set(form) <= said
        assert all(set(field) <= said for field in form["properties"].values())
