"""Each figure, against a table small enough to work by hand."""

import pytest

from job_board.evaluation.ratings.figures import (
    Compared,
    Moved,
    Share,
    best_fixed_answer,
    equal,
    good_labels_found,
    good_ratings_deserved,
    mean_distance,
    mean_lean,
    moved,
    same_order,
    within_one,
    without_a_fit,
)


def rated(number: int, label: int, score: int, fit: int | None, run: int = 1) -> Compared:
    return Compared(number=number, run=run, label=label, score=score, fit=fit)


TABLE = [
    rated(1, label=5, score=5, fit=90),
    rated(2, label=4, score=2, fit=40),
    rated(3, label=3, score=4, fit=60),
    rated(4, label=2, score=2, fit=None),  # ordered by its score, which stands for 25
    rated(5, label=1, score=2, fit=5),
    rated(6, label=4, score=5, fit=60),
    rated(7, label=3, score=4, fit=55),
]


def test_equal_and_within_one_of_the_label() -> None:
    assert equal(TABLE) == Share(2, 7)  # 1 and 4
    assert within_one(TABLE) == Share(6, 7)  # all but 2


def test_the_best_that_one_answer_given_every_time_would_do() -> None:
    # Labels 5, 4, 3, 2, 1, 4 and 3. Always 3 or always 4 equals two of them and is
    # within one of five; of two that do as well, the lower one is named.
    assert best_fixed_answer(TABLE, equal) == (3, Share(2, 7))
    assert best_fixed_answer(TABLE, within_one) == (3, Share(5, 7))
    low = [rated(number, label, score=5, fit=90) for number, label in enumerate((1, 1, 2, 3), 1)]
    assert best_fixed_answer(low, equal) == (1, Share(2, 4))
    assert best_fixed_answer(low, within_one) == (2, Share(4, 4))


def test_the_mean_distance_and_which_way_the_ratings_lean() -> None:
    # Away by 0, 2, 1, 0, 1, 1 and 1; number 2 is below its label and the rest above.
    assert mean_distance(TABLE) == pytest.approx(6 / 7)
    assert mean_lean(TABLE) == pytest.approx(2 / 7)


def test_good_postings_rated_good_and_good_ratings_the_person_agrees_with() -> None:
    assert good_labels_found(TABLE) == Share(2, 3)  # of 1, 2 and 6, all but 2
    assert good_ratings_deserved(TABLE) == Share(2, 4)  # of 1, 3, 6 and 7, only 1 and 6


def test_the_pairs_the_fit_puts_in_the_labels_order() -> None:
    # Of 21 pairs, 2 and 6, and 3 and 7, have one label. The fit has 2 below
    # both 3 and 7, though it is labeled above them, and ties 6 with 3.
    assert same_order(TABLE) == Share(16.5, 19)


def test_a_rating_with_no_fit_is_ordered_by_what_its_score_stands_for() -> None:
    assert without_a_fit(TABLE) == 1
    above = rated(8, label=3, score=2, fit=26)
    below = rated(8, label=3, score=2, fit=24)
    assert same_order([TABLE[3], above]) == Share(1, 1)
    assert same_order([TABLE[3], below]) == Share(0, 1)


def test_a_rating_of_1_comes_last_whatever_its_fit_as_in_the_leads_list() -> None:
    lowest = rated(1, label=1, score=1, fit=40)
    assert same_order([lowest, rated(2, label=2, score=2, fit=30)]) == Share(1, 1)
    # Below even a fit of 0, and with no fit of its own.
    assert same_order([lowest, rated(2, label=2, score=2, fit=0)]) == Share(1, 1)
    assert same_order([rated(1, 1, 1, None), rated(2, 2, 2, 0)]) == Share(1, 1)
    # Two of them tie, however far apart their fits are.
    assert same_order([lowest, rated(2, label=2, score=1, fit=10)]) == Share(0.5, 1)


def test_only_ratings_of_one_run_are_paired() -> None:
    first = [rated(1, 5, 5, 90), rated(2, 1, 2, 10)]
    second = [rated(1, 5, 5, 5, run=2), rated(2, 1, 2, 10, run=2)]
    assert same_order(first + second) == Share(1, 2)


def test_nothing_to_count_is_none_of_none() -> None:
    assert equal([]) == good_labels_found([]) == same_order([]) == Share(0, 0)
    assert mean_distance([]) is None
    assert mean_lean([]) is None


def test_how_far_the_ratings_of_one_posting_move_between_runs() -> None:
    table = [
        # The score stays; the fit moves by 12.
        rated(1, 4, 4, 80, run=1),
        rated(1, 4, 4, 74, run=2),
        rated(1, 4, 4, 86, run=3),
        # The score moves by 2; one fit was left out, so 10 lies between the rest.
        rated(2, 2, 1, 20, run=1),
        rated(2, 2, 3, None, run=2),
        rated(2, 2, 2, 30, run=3),
        # Rated twice, with a fit only once: a score to compare and no fit.
        rated(4, 5, 5, 90, run=1),
        rated(4, 5, 5, None, run=2),
        # Rated once only, so nothing to compare.
        rated(3, 3, 3, 50),
    ]
    assert moved(table) == Moved(
        same_score=Share(2, 3), furthest_score=2, with_two_fits=2, mean_fit=11, furthest_fit=12
    )


def test_ratings_of_one_run_do_not_move() -> None:
    assert moved(TABLE) is None
