"""The marks: right, wrong, missing and guess, on fields that have nothing to do with interviews."""

import pytest

from job_board.evaluation.marking import Expected, Found, KeyWords, Marks, Outcome, filled, mark


def outcome(expected: Expected, found: Found, *, given: bool = True) -> Outcome:
    marks = mark({"field": expected}, {"field": found}, {"field"} if given else set())
    return marks.outcomes["field"]


@pytest.mark.parametrize(
    ("expected", "found", "is_marked"),
    [
        # Names and numbers, exactly.
        ("boston", "boston", "right"),
        ("boston", "salem", "wrong"),
        (0, 0, "right"),
        (0, 1, "wrong"),
        (False, False, "right"),
        (False, True, "wrong"),
        (4, None, "missing"),
        (None, None, "right"),
        (None, 4, "guess"),
        # Lists, as sets.
        (frozenset({"a", "b"}), frozenset({"b", "a"}), "right"),
        (frozenset({"a", "b"}), frozenset({"a"}), "wrong"),
        (frozenset({"a", "b"}), frozenset({"a", "c"}), "wrong"),
        (frozenset({"a", "b"}), frozenset({"a", "b", "c"}), "guess"),
        (frozenset({"a", "b"}), frozenset(), "missing"),
        (frozenset(), frozenset(), "right"),
        (frozenset(), frozenset({"a"}), "guess"),
    ],
)
def test_a_field_given_is_marked_by_what_it_holds(
    expected: Expected, found: Found, is_marked: Outcome
) -> None:
    assert outcome(expected, found) == is_marked


TWO_RULES = KeyWords((("travel",), ("weekend", "saturday")))


@pytest.mark.parametrize(
    ("expected", "found", "is_marked"),
    [
        (TWO_RULES, ("No Travel at all", "Never on a Saturday"), "right"),
        (TWO_RULES, ("Never on weekends", "No travel"), "right"),
        (TWO_RULES, ("No travel",), "wrong"),
        (TWO_RULES, ("No travel on weekends",), "wrong"),  # one text for two items
        (TWO_RULES, ("No travel", "A short commute"), "wrong"),
        (TWO_RULES, ("No travel", "No weekends", "A short commute"), "guess"),
        (TWO_RULES, (), "missing"),
        (KeyWords(()), (), "right"),
        (KeyWords(()), ("No travel",), "guess"),
    ],
)
def test_free_text_is_marked_by_its_count_and_its_key_words(
    expected: Expected, found: Found, is_marked: Outcome
) -> None:
    assert outcome(expected, found) == is_marked


@pytest.mark.parametrize("found", ["boston", "salem", False, frozenset({"a"})])
def test_a_field_filled_that_nobody_gave_is_a_guess_even_when_it_is_right(found: Found) -> None:
    assert outcome(found, found, given=False) == "guess"


def test_a_field_left_empty_that_nobody_gave_is_right_only_when_nothing_was_expected() -> None:
    assert outcome(frozenset(), frozenset(), given=False) == "right"
    assert outcome("boston", None, given=False) == "missing"


def test_a_field_expected_and_absent_is_missing_whatever_was_expected() -> None:
    marks = mark({"city": "boston", "days": frozenset()}, {}, {"city", "days"})
    assert marks.outcomes == {"city": "missing", "days": "missing"}


def test_a_field_nobody_expected_is_a_guess_even_when_it_holds_nothing() -> None:
    marks = mark({"city": "boston"}, {"city": "boston", "days": frozenset()}, {"city", "days"})
    assert marks.outcomes == {"city": "right", "days": "guess"}


def test_the_share_right_is_out_of_the_fields_expected_and_guesses_are_counted_apart() -> None:
    marks = mark(
        {"a": 1, "b": 2, "c": 3, "d": 4},
        {"a": 1, "b": 9, "d": 4, "e": 5},
        {"a", "b", "c", "e"},
    )
    assert marks.named("right") == ["a"]
    assert marks.named("wrong") == ["b"]
    assert marks.named("missing") == ["c"]
    assert marks.named("guess") == ["d", "e"]
    assert marks.expected == 4
    assert marks.share_right == 0.25


def test_an_early_guess_stands_beside_the_mark_and_one_still_a_guess_is_not_counted_twice() -> None:
    expected = {"a": 1, "b": 2, "c": 3, "d": 4}
    marks = mark(expected, {"a": 1, "b": 9, "c": 3, "d": 4}, {"a", "b", "d"}, {"c", "b", "a"})
    assert marks.outcomes == {"a": "right", "b": "wrong", "c": "guess", "d": "right"}
    assert marks.early == ("a", "b")


def test_a_field_is_filled_when_it_holds_something() -> None:
    found: dict[str, Found] = {"a": None, "b": frozenset(), "c": (), "d": False, "e": 0, "f": "x"}
    assert filled(found) == {"d", "e", "f"}


def test_nothing_expected_and_nothing_found_is_all_right() -> None:
    assert Marks({}, 0).share_right == 1.0
