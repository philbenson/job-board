"""The printed report, each figure in it worked out by hand from the ratings its test makes up."""

import re
from collections import Counter
from typing import Any

import pytest

from job_board.evaluation.ratings.labeled_set import LabeledSet
from job_board.evaluation.ratings.report import FURTHEST_SHOWN, agreement
from job_board.evaluation.ratings.runs import Outcomes, Plan, Rated, Tokens
from job_board.evaluation.settings import MEASURED
from job_board.scoring.model import EFFORT, Rating

ORDER = "pairs with different labels that the fit puts in the same order, a rating of 1 last:"


def labeled(*postings: dict[str, Any], **others: Any) -> LabeledSet:
    return LabeledSet.model_validate(
        {
            "profile": {"target_titles": ["Backend Engineer"]},
            "postings": [
                {"company_name": "Fennimore Ledgers", "location": None, "content_html": None}
                | {"title": "Backend Engineer"}
                | posting
                for posting in postings
            ],
            **others,
        }
    )


def rated(number: int, score: int, fit: int | None = None, run: int = 1, **details: Any) -> Rated:
    reason = details.pop("reason", f"Reason {number}.{run}.")
    return Rated(number, run, Rating(score=score, reason=reason, fit=fit, **details))


def lines(plan: Plan, outcomes: Outcomes) -> list[str]:
    # Runs of spaces align the figures; what matters here is what each line says.
    return [" ".join(line.split()) for line in agreement(plan, outcomes).splitlines()]


def test_each_figure_stands_with_its_count() -> None:
    # Labels 5, 4, 2, 1 and scores 5, 3, 4, 1; the third has no fit, so it stands at 75.
    plan = Plan(labeled({"label": 5}, {"label": 4}, {"label": 2}, {"label": 1}))
    outcomes = Outcomes(
        calls=4, rated=[rated(1, 5, 90), rated(2, 3, 55), rated(3, 4), rated(4, 1, 10)]
    )
    printed = lines(plan, outcomes)
    for line in (
        "4 postings in the file, 4 to rate: 4 calls planned, 4 rated",
        "equal to the label: 2 of 4 (50%); always answering 1 gives 1",
        # Always 4 is within one of 5 and 4, and always 2 of 2 and 1.
        "within one of it: 3 of 4 (75%); always answering 1 gives 2",
        "distance from it: 0.75 on average over 4 ratings",
        # 0, -1, +2 and 0 add up to +1 over four.
        "lean: 0.25 too high on average over 4 ratings",
        "labeled 4 or 5 and rated so: 1 of 2 (50%); the rest are leads missed",
        "rated 4 or 5 and labeled so: 1 of 2 (50%); the rest are time wasted",
        # Six pairs, and only the second and third stand the wrong way round.
        f"{ORDER} 5 of 6 (83%)",
        "1 rating has no fit, and stands in that order where its score does",
    ):
        assert line in printed


def test_it_opens_on_what_was_measured_so_two_reports_can_be_told_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, outcomes = Plan(labeled({"label": 3})), Outcomes(calls=1, rated=[rated(1, 3, 50)])
    first = lines(plan, outcomes)[0]
    measured = rf"Measured: {MEASURED.model}, effort {EFFORT}, instructions \w{{8}}, on [\d-]{{10}}"
    assert re.fullmatch(measured, first)
    monkeypatch.setattr("job_board.evaluation.ratings.report.INSTRUCTIONS", "Rate it another way.")
    assert lines(plan, outcomes)[0] != first


def test_a_percentage_is_cut_and_never_rounded_up_or_a_whole_one_short() -> None:
    plan = Plan(labeled(*[{"label": 3}] * 200))
    for equal, share in ((58, "58 of 200 (29%)"), (199, "199 of 200 (99%)")):
        ratings = [rated(each, 3 if each <= equal else 5) for each in range(1, 201)]
        printed = lines(plan, Outcomes(calls=200, rated=ratings))
        assert f"equal to the label: {share}; always answering 3 gives 200" in printed


def test_a_count_keeps_every_digit_and_its_half() -> None:
    # 400 postings labeled 5 and 400 labeled 4: every pair is in order but one, which ties.
    plan = Plan(labeled(*[{"label": 5}] * 400, *[{"label": 4}] * 400))
    ratings = [rated(1, 5, 80), *(rated(each, 5, 90) for each in range(2, 401))]
    ratings += [rated(401, 4, 80), *(rated(each, 4, 70) for each in range(402, 801))]
    printed = lines(plan, Outcomes(calls=800, rated=ratings))
    assert any(line.endswith(": 159999.5 of 160000 (99%)") for line in printed)


def test_a_lean_too_small_to_show_is_none() -> None:
    plan = Plan(labeled(*[{"label": 3}] * 201))
    for score in (2, 4):
        ratings = [rated(1, score), *(rated(each, 3) for each in range(2, 202))]
        printed = lines(plan, Outcomes(calls=201, rated=ratings))
        assert "lean: none on average over 201 ratings" in printed
    # Over two ratings fewer the same one point is half a hundredth, and shows.
    printed = lines(plan, Outcomes(calls=201, rated=ratings[:199]))
    assert "lean: 0.01 too high on average over 199 ratings" in printed


def test_a_tie_counts_as_half_a_pair() -> None:
    plan = Plan(labeled({"label": 5}, {"label": 4}))
    printed = lines(plan, Outcomes(calls=2, rated=[rated(1, 4, 80), rated(2, 4, 80)]))
    assert f"{ORDER} 0.5 of 1 (50%)" in printed


def test_a_rating_that_never_came_is_counted_apart_and_is_no_disagreement() -> None:
    plan = Plan(labeled(*[{"label": 3}] * 7))
    outcomes = Outcomes(
        calls=7,
        rated=[rated(1, 3, 50)],
        no_rating=Counter({"unreadable": 2, "cut-off": 1}),
        failed=Counter({"server-error": 1, "timed-out": 1}),
    )
    printed = lines(plan, outcomes)
    assert "7 postings in the file, 7 to rate: 7 calls planned, 1 rated" in printed
    assert "no rating in the answer (refusals are here): 2" in printed
    assert "answer cut off: 1" in printed
    assert "request failed: 2 (1 server-error, 1 timed-out)" in printed
    assert "never answered: 1" in printed
    assert "equal to the label: 1 of 1 (100%); always answering 3 gives 1" in printed


def test_with_nothing_to_count_it_says_so_instead_of_a_share() -> None:
    plan = Plan(labeled({"label": 2}))
    printed = lines(plan, Outcomes(calls=1, rated=[rated(1, 2, 20)]))
    assert "labeled 4 or 5 and rated so: nothing to count" in printed
    nothing = lines(plan, Outcomes(calls=1, no_rating=Counter({"unreadable": 1})))
    assert "Nothing was rated, so there is nothing to compare" in nothing
    assert not any(line.startswith("equal") for line in nothing)


def test_workplace_and_pay_are_marked_only_where_the_board_does_not_give_them() -> None:
    stated = {"stated_workplace": "remote", "stated_pay": {"low": 180_000, "high": 200_000}}
    plan = Plan(
        labeled(
            {"label": 3, **stated},
            {"label": 3, **stated},
            {"label": 3, **stated},
            {"label": 3, **stated, "workplace": "remote", "pay_summary": "$180,000 - $200,000"},
            {"label": 3},
        )
    )
    outcomes = Outcomes(
        calls=5,
        rated=[
            rated(1, 3, workplace="remote", posted_pay_low=180_000, posted_pay_high=200_000),
            rated(2, 3, workplace="hybrid", posted_pay_low=180_000),
            rated(3, 3),
            rated(4, 3, workplace="on-site"),
            rated(5, 3, workplace="on-site"),
        ],
    )
    printed = lines(plan, outcomes)
    assert "workplace: 1 of 3 (33%) right, 1 wrong, 1 missing" in printed
    assert "pay: 1 of 3 (33%) right, 1 wrong, 1 missing" in printed
    assert (
        "Where the job board gives them itself, nothing is marked: workplace of 1, pay of 1"
        in printed
    )


def test_a_pay_or_a_workplace_the_text_does_not_state_is_counted_as_made_up() -> None:
    silent = {"label": 3, "stated_workplace": "none", "stated_pay": "none"}
    plan = Plan(
        labeled(
            silent,
            silent,
            {"label": 3, "stated_pay": {"low": 180_000, "high": 200_000}},
            {**silent, "workplace": "remote", "pay_summary": "$180,000"},
        )
    )
    invented: dict[str, Any] = {
        "workplace": "on-site",
        "posted_pay_low": 250_000,
        "posted_pay_high": 300_000,
    }
    ratings = [rated(1, 3, **invented), rated(2, 3), rated(3, 3), rated(4, 3, **invented)]
    printed = lines(plan, Outcomes(calls=4, rated=ratings))
    assert "workplace: 1 of 2 (50%) right, 0 wrong, 0 missing, 1 made up" in printed
    assert "pay: 1 of 3 (33%) right, 0 wrong, 1 missing, 1 made up" in printed


def test_a_file_that_notes_no_silent_posting_never_says_nothing_was_made_up() -> None:
    plan = Plan(labeled({"label": 3, "stated_workplace": "remote"}, {"label": 3}))
    ratings = [rated(1, 3, workplace="remote"), rated(2, 3, workplace="on-site")]
    printed = lines(plan, Outcomes(calls=2, rated=ratings))
    assert "workplace: 1 of 1 (100%) right, 0 wrong, 0 missing" in printed
    assert not any(line.startswith("pay:") or "made up" in line for line in printed)


def test_postings_left_out_before_any_rating_are_named_with_their_labels() -> None:
    plan = Plan(
        labeled(
            {"label": 4, "title": "Sales Manager"},
            {"label": 1, "title": "Backend Engineer"},
            {"label": 1, "title": "Retail Backend Developer"},
            filter_words={"words": ["retail"]},
        )
    )
    assert plan.to_rate == [2]
    printed = lines(plan, Outcomes(calls=1, rated=[rated(2, 1, 0)]))
    start = printed.index(
        "Left out before any rating, as the service leaves them out: 2, of which 1 labeled 4 or 5"
    )
    assert printed[start + 1 : start + 3] == [
        "posting 1, labeled 4: Sales Manager, Fennimore Ledgers"
        " (its title is outside the titles searched for)",
        'posting 3, labeled 1: Retail Backend Developer, Fennimore Ledgers (word: "retail")',
    ]


def test_a_posting_the_person_pasted_is_rated_whatever_its_title_and_place() -> None:
    sales = {"label": 4, "title": "Sales Manager"}
    retail = {"label": 1, "title": "Retail Backend Developer"}
    plan = Plan(
        labeled(
            sales,
            {**sales, "pasted": True},
            retail,
            {**retail, "pasted": True},
            {"label": 2, "pasted": False},
            filter_words={"words": ["retail"]},
        )
    )
    assert plan.to_rate == [2, 4, 5]
    assert plan.left_out.keys() == {1, 3}


def test_the_furthest_postings_come_first_with_both_reasons() -> None:
    plan = Plan(
        labeled(
            {"label": 5, "why": "My old\nteam."},
            {"label": 1},
            {"label": 3},
            {"label": 2, "title": "Backend\x1b[31m Engineer"},
        )
    )
    outcomes = Outcomes(
        calls=4, rated=[rated(1, 4, 80), rated(2, 5, 95), rated(3, 3, 50), rated(4, 3, 50)]
    )
    printed = lines(plan, outcomes)
    start = printed.index("Furthest from their label")
    assert printed[start + 1 : start + 9] == [
        "posting 2, labeled 1, rated 5: Backend Engineer, Fennimore Ledgers",
        "the rating says: Reason 2.1.",
        "posting 1, labeled 5, rated 4: Backend Engineer, Fennimore Ledgers",
        "the label says: My old team.",
        "the rating says: Reason 1.1.",
        "posting 4, labeled 2, rated 3: Backend [31m Engineer, Fennimore Ledgers",
        "the rating says: Reason 4.1.",
        "",
    ]
    assert "\x1b" not in agreement(plan, outcomes)


def test_it_shows_only_so_many_of_the_furthest_and_says_how_many_more() -> None:
    count = FURTHEST_SHOWN + 2
    plan = Plan(labeled(*[{"label": 1}] * count))
    printed = lines(plan, Outcomes(count, [rated(each + 1, 2, 25) for each in range(count)]))
    assert sum(line.startswith("posting ") for line in printed) == FURTHEST_SHOWN
    assert "and 2 more not equal to their label" in printed


def test_several_runs_show_each_run_and_how_far_the_ratings_moved() -> None:
    plan = Plan(labeled({"label": 4}, {"label": 2}), times=2)
    assert plan.calls == 4
    outcomes = Outcomes(
        calls=4,
        rated=[
            rated(1, 4, 80),
            rated(2, 2, 30),
            rated(1, 4, 70, run=2),
            rated(2, 4, 60, run=2, reason="It reads well."),
        ],
    )
    printed = lines(plan, outcomes)
    assert "2 postings in the file, 2 to rate 2 times: 4 calls planned, 4 rated" in printed
    assert "run 1: equal to the label 2 of 2 (100%), within one of it 2 of 2 (100%)" in printed
    assert "run 2: equal to the label 1 of 2 (50%), within one of it 1 of 2 (50%)" in printed
    assert "given one score every time: 1 of 2 (50%); the furthest moved by 2" in printed
    # 10 for the first posting, 30 for the second.
    assert "fit moved by 20.0 on average over 2 postings, by 30 at most" in printed
    # The reason beside a label is the one given with the score furthest from it.
    place = printed.index("posting 2, labeled 2, rated 2, 4: Backend Engineer, Fennimore Ledgers")
    assert printed[place + 1] == "the rating says: It reads well."


def test_the_tokens_are_those_the_answers_named() -> None:
    plan = Plan(labeled({"label": 3}, about="Made up."))
    outcomes = Outcomes(calls=1, rated=[rated(1, 3, 50)], tokens=Tokens(12_000, 9_000, 800))
    printed = lines(plan, outcomes)
    assert printed[1] == "Made up."
    assert printed[-2] == "Tokens: 12,000 read (9,000 of them from the cache), 800 written"
    unknown = lines(plan, Outcomes(calls=1, rated=[rated(1, 3, 50)]))
    assert unknown[-2] == "Tokens: the answers named none"


def test_it_ends_by_saying_the_report_is_as_private_as_the_file() -> None:
    plan = Plan(labeled({"label": 3}))
    printed = lines(plan, Outcomes(calls=1, rated=[rated(1, 3, 50)]))
    assert printed[-1] == "This report quotes the file: keep it outside the repository too"


@pytest.mark.parametrize(
    ("postings", "times", "said"),
    [
        (
            1,
            1,
            [
                "1 posting in the file, 1 to rate: 1 call planned, 1 rated",
                "distance from it: 1.00 on average over 1 rating",
                "lean: 1.00 too high on average over 1 rating",
            ],
        ),
        (
            2,
            1,
            [
                "2 postings in the file, 2 to rate: 2 calls planned, 2 rated",
                "distance from it: 1.00 on average over 2 ratings",
                "lean: 1.00 too high on average over 2 ratings",
            ],
        ),
        (1, 2, ["fit moved by 10.0 on average over 1 posting, by 10 at most"]),
        (2, 2, ["fit moved by 10.0 on average over 2 postings, by 10 at most"]),
    ],
)
def test_it_says_one_as_one_and_two_as_two(postings: int, times: int, said: list[str]) -> None:
    plan = Plan(labeled(*[{"label": 3}] * postings), times)
    ratings = [
        rated(number, 4, 60 + 10 * run, run)
        for run in range(1, times + 1)
        for number in range(1, postings + 1)
    ]
    printed = lines(plan, Outcomes(plan.calls, ratings))
    assert [line for line in said if line not in printed] == []
