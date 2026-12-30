"""The labeled file: every fault named before anything is sent, and where it may be kept."""

import json
from pathlib import Path
from typing import Any

import pytest
from repository_paths import REPOSITORY

from job_board.evaluation.people.everyone import PEOPLE
from job_board.evaluation.ratings.labeled_set import (
    INVENTED,
    STATES_NONE,
    LabeledPosting,
    LabeledSet,
    UnusableFile,
    read_labeled_set,
)
from job_board.evaluation.ratings.runs import Plan
from job_board.postings.head import PostingHead
from job_board.postings.reading import text_to_rate
from job_board.title_filters.checks import Drop, Seeker
from job_board.title_filters.search_and_checks import drops_among


def posting(**changes: Any) -> dict[str, Any]:
    return {
        "title": "Backend Engineer",
        "company_name": "Fennimore Ledgers",
        "location": "Boston, MA",
        "content_html": "<p>Python services.</p>",
        "label": 4,
        **changes,
    }


def document(*postings: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {
        "profile": {"target_titles": ["Backend Engineer"]},
        "postings": list(postings),
        **changes,
    }


def read(folder: Path, content: object) -> LabeledSet:
    path = folder / "labeled.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    return read_labeled_set(path)


def faults(folder: Path, content: object) -> list[str]:
    with pytest.raises(UnusableFile) as refused:
        read(folder, content)
    return refused.value.reasons


def test_a_file_reads_as_the_postings_columns_and_their_labels(tmp_path: Path) -> None:
    labeled = read(
        tmp_path,
        document(
            posting(),
            posting(
                company_name=None,
                board="larkmoor",
                location=None,
                content_html=None,
                workplace="hybrid",
                pay_summary="$180,000",
                stated_workplace="remote",
                stated_pay={"low": 180_000, "high": 180_000},
                why="Too far.",
            ),
        ),
    )
    first, second = labeled.postings
    assert (first.company, first.company_is_the_board) == ("Fennimore Ledgers", False)
    assert (second.company, second.company_is_the_board) == ("larkmoor", True)
    assert labeled.filter_words is None


def test_every_column_reaches_the_row_the_service_rates_and_the_one_it_checks() -> None:
    labeled = LabeledPosting.model_validate(
        posting(
            workplace="hybrid",
            pay_summary="$180,000",
            source_level="Senior",
            why="Near.",
            stated_workplace="remote",
        )
    )
    assert text_to_rate(labeled.as_chosen(1)).splitlines() == [
        "Title: Backend Engineer",
        "Company: Fennimore Ledgers",
        "Location: Boston, MA",
        "Workplace: hybrid",
        "Pay: $180,000",
        "Level (the source's own tag, which may be wrong): Senior",
        "Description: Python services.",
    ]
    assert labeled.as_head(1) == PostingHead(
        id=1,
        title="Backend Engineer",
        company="Fennimore Ledgers",
        place="Boston, MA",
        workplace="hybrid",
    )
    unnamed = LabeledPosting.model_validate(posting(company_name=None, board="larkmoor"))
    assert "Company: larkmoor (the name of its job board)" in text_to_rate(unnamed.as_chosen(1))


@pytest.mark.parametrize(
    ("changes", "fault"),
    [
        ({"label": 0}, "posting 2: label: Input should be greater than or equal to 1"),
        ({"label": 6}, "posting 2: label: Input should be less than or equal to 5"),
        ({"label": "4"}, "posting 2: label: Input should be a valid integer"),
        ({"label": None}, "posting 2: label: Input should be a valid integer"),
        ({"title": " "}, "posting 2: title: must not be empty"),
        ({"company_name": ""}, "posting 2: company_name: must not be empty"),
        ({"board": " "}, "posting 2: board: must not be empty"),
        (
            {"company_name": None},
            "posting 2: must have a company_name, or else the name of its board",
        ),
        (
            {"workplace": "Remote"},
            "posting 2: workplace: Input should be 'remote', 'hybrid' or 'on-site'",
        ),
        (
            {"stated_workplace": "office"},
            "posting 2: stated_workplace: Input should be 'remote', 'hybrid', 'on-site' or 'none'",
        ),
        (
            {"stated_pay": {"low": 2, "high": 1}},
            "posting 2: stated_pay: low must not be above high",
        ),
        (
            {"stated_pay": {"low": 0, "high": 1}},
            "posting 2: stated_pay.low: Input should be greater than or equal to 1",
        ),
        ({"stated_pay": {"low": 2}}, "posting 2: stated_pay.high: Field required"),
        (
            {"stated_pay": "nothing"},
            "posting 2: stated_pay: must be a low and a high, "
            "or 'none' where the posting gives none in US dollars",
        ),
        ({"pasted": "yes"}, "posting 2: pasted: Input should be a valid boolean"),
        ({"lable": 4}, "posting 2: lable: Extra inputs are not permitted"),
    ],
)
def test_a_fault_in_a_posting_is_named_with_its_number(
    tmp_path: Path, changes: dict[str, Any], fault: str
) -> None:
    assert faults(tmp_path, document(posting(), posting(**changes))) == [fault]


@pytest.mark.parametrize("name", ["title", "location", "content_html", "label"])
def test_a_posting_must_say_even_that_a_column_is_empty(tmp_path: Path, name: str) -> None:
    lacking = posting()
    del lacking[name]
    assert faults(tmp_path, document(lacking)) == [f"posting 1: {name}: Field required"]


@pytest.mark.parametrize(
    ("changes", "fault"),
    [
        ({"labels": []}, "labels: Extra inputs are not permitted"),
        ({"postings": []}, "postings: List should have at least 1 item"),
        ({"profile": {}}, "profile: must have a target title"),
        (
            {"profile": {"target_titles": ["Backend Engineer", " "]}},
            "profile: target_titles.2: A target title cannot be blank",
        ),
        (
            {"profile": {"target_titles": ["Backend Engineer"], "own_rule": None}},
            "profile.own_rule: Extra inputs are not permitted",
        ),
        (
            {"profile": {"target_titles": ["Baker"], "pay": {"floor_usd": 2, "ask_usd": 1}}},
            "profile.pay.ask_usd: ",
        ),
        ({"filter_words": {"words": ["!"]}}, "filter_words.words.1: "),
    ],
    ids=[
        "unknown-name",
        "no-postings",
        "no-titles",
        "blank-title",
        "unknown-section",
        "pay-rule",
        "unreadable-word",
    ],
)
def test_a_fault_outside_the_postings_is_named_by_its_place(
    tmp_path: Path, changes: dict[str, Any], fault: str
) -> None:
    [found] = faults(tmp_path, document(posting(), **changes))
    assert found.startswith(fault)


def test_every_fault_is_named_at_once(tmp_path: Path) -> None:
    broken = document(posting(label=9), posting(), posting(title=""), profile={})
    assert [each.split(": ")[0] for each in faults(tmp_path, broken)] == [
        "profile",
        "posting 1",
        "posting 3",
    ]


def test_a_file_that_is_not_json_or_not_there_is_refused(tmp_path: Path) -> None:
    [fault] = faults(tmp_path, '{"profile":')
    assert fault.startswith("Invalid JSON")
    with pytest.raises(UnusableFile) as missing:
        read_labeled_set(tmp_path / "nowhere.json")
    assert missing.value.reasons == ["the file cannot be read: FileNotFoundError"]


def test_a_file_inside_the_repository_is_refused_unread(tmp_path: Path) -> None:
    # No such file is there, so a refusal that came from reading it would say so.
    inside = REPOSITORY / "backend" / "temp" / "my-labels.json"
    link = tmp_path / "outside.json"
    link.symlink_to(inside)
    for path in (inside, link):
        with pytest.raises(UnusableFile) as refused:
            read_labeled_set(path)
        [fault] = refused.value.reasons
        assert "keep it outside the repository" in fault


def test_a_file_inside_another_copy_of_the_repository_is_refused_too(tmp_path: Path) -> None:
    (tmp_path / "copy" / "backend" / "src" / "job_board").mkdir(parents=True)
    [fault] = faults(tmp_path / "copy", document(posting()))
    assert "keep it outside the repository" in fault


def test_the_invented_set_is_one_made_up_person_and_says_its_labels_measure_nobody() -> None:
    labeled = read_labeled_set(INVENTED)
    assert labeled.profile in [person.expected for person in PEOPLE]
    assert labeled.about is not None
    assert "invented" in labeled.about
    assert "measure nothing about a real person" in labeled.about
    assert {each.label for each in labeled.postings} == {1, 2, 3, 4, 5}
    assert all(each.why for each in labeled.postings)


def test_the_invented_set_holds_a_pasted_posting_whose_title_would_be_dropped() -> None:
    labeled = read_labeled_set(INVENTED)
    [pasted] = [each for each in labeled.postings if each.pasted]
    seeker = Seeker(labeled.profile, labeled.own_words)
    assert drops_among(seeker, [pasted.as_head(1)]) == {1: Drop("language", "Ruby")}


def test_the_invented_set_rates_a_posting_that_states_no_pay_and_one_that_states_no_workplace() -> (
    None
):
    plan = Plan(read_labeled_set(INVENTED))
    postings = dict(plan.labeled.numbered)
    asked = [postings[number] for number in plan.to_rate]
    # What the board gives in a field of its own is shown to the model, so it would not be made up.
    assert any(each.stated_pay == STATES_NONE and not each.pay_summary for each in asked)
    assert any(each.stated_workplace == STATES_NONE and not each.workplace for each in asked)
