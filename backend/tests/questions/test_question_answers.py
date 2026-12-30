"""An answer's text turned into what the page shows: words, and the leads its markers name."""

import time

import pytest
from marked_leads import KEPT_LEAD

from job_board.leads.listing import Lead
from job_board.questions.answer import AnswerPart, LeadPart, NamedLead, answer_parts, named_lead


def lead(posting_id: int) -> NamedLead:
    return NamedLead(
        posting_id=posting_id,
        title=f"Engineer {posting_id}",
        company="Example Co",
        url=f"https://boards.example.com/jobs/{posting_id}",
        source="greenhouse",
    )


GIVEN = {12: lead(12), 7: lead(7)}


def shown(parts: list[AnswerPart]) -> list[str | int]:
    """Each part by its words, or by the id of the lead it is."""
    return [part.lead.posting_id if isinstance(part, LeadPart) else part.text for part in parts]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Look at [lead 12] first.", ["Look at ", 12, " first."]),
        ("[lead 12], then [lead 7], then [lead 12].", [12, ", then ", 7, ", then ", 12, "."]),
        ("Try [Lead #12] or [lead: 7]", ["Try ", 12, " or ", 7]),
        ("Two pay it: [leads 12, 7].", ["Two pay it: ", 12, ", ", 7, "."]),
        ("[lead 12: Engineer 7] pays most.", [12, " pays most."]),
        ("See [lead id 12] and [Leads ID: 7, 12", ["See ", 12, " and ", 7, ", ", 12]),
        ("Line one.\n\n[lead 7]\n", ["Line one.\n\n", 7]),
    ],
)
def test_a_marker_of_a_lead_the_tools_gave_becomes_that_lead(
    said: str, expected: list[str | int]
) -> None:
    parts = answer_parts(said, GIVEN)
    assert shown(parts) == expected
    assert [part.lead for part in parts if isinstance(part, LeadPart)] == [
        GIVEN[one] for one in expected if isinstance(one, int)
    ]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("The best is [lead 99].", "The best is."),
        ("Both [lead 99] and this", "Both and this"),
        ("The [lead id 99] and the [lead with id 99] pay", "The and the pay"),
        ("It ends with [lead 99", "It ends with"),
        ("So many: [lead 99999999999999999999999999]", "So many:"),
        ("[lead 99, 98] and [leads 97 and 96]", "and"),
    ],
)
def test_any_other_marker_is_dropped_with_no_trace_of_its_id(said: str, expected: str) -> None:
    assert shown(answer_parts(said, GIVEN)) == [expected]


@pytest.mark.parametrize(
    "said",
    [
        "They want a [Lead Engineer] now.",
        "Ask about the [lead time is three weeks] rule.",
        "[lead ninety-nine] pays, and so does [lead]",
        "It says [leading the work",
    ],
)
def test_words_in_brackets_that_hold_no_number_stay_words(said: str) -> None:
    assert shown(answer_parts(said, GIVEN)) == [said]


@pytest.mark.parametrize("blank", [" ", "\t"], ids=["spaces", "tabs"])
def test_a_long_run_of_blanks_is_kept_and_read_at_once(blank: str) -> None:
    # An answer is parted on the event loop, where nobody else is answered meanwhile.
    said = f"Two fit:{blank * 100_000}the first."
    started = time.monotonic()
    assert shown(answer_parts(said, GIVEN)) == [said]
    assert time.monotonic() - started < 1


def test_an_answer_of_nothing_but_unknown_markers_is_no_answer() -> None:
    assert answer_parts(" [lead 99] \n[lead 98]", GIVEN) == []


def test_an_address_the_model_writes_stays_words() -> None:
    said = "Apply at https://elsewhere.example.com/apply/[lead 99]"
    assert shown(answer_parts(said, GIVEN)) == ["Apply at https://elsewhere.example.com/apply/"]


def test_what_the_table_cannot_keep_or_a_page_would_misshow_is_left_out() -> None:
    said = "It\x00 pays\x1b \ud800well\u202e, by [lead 12]\r\nand so on."
    assert shown(answer_parts(said, GIVEN)) == ["It pays well, by ", 12, "\nand so on."]


def test_an_answer_keeps_a_boards_address_and_none_that_a_person_gave() -> None:
    """An answer outlives a job that its person removes, or whose address they take back."""
    listed = Lead.model_validate({**KEPT_LEAD, "posting_id": 12, "url": "https://example.com/12"})
    added = listed.model_copy(update={"source": "own"})
    assert [named_lead(lead).url for lead in (listed, added)] == ["https://example.com/12", ""]
