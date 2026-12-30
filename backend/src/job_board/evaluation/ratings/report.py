"""What a run says: what it measured, each figure with its count, then the furthest postings.

A workplace or a pay is marked only where the posting's own columns do not give
it. Where they do, the model is shown the answer, and the service shows the
column's whatever the rating says.

Titles, companies and reasons are printed on a terminal and were written by
strangers, so a character that does not print becomes a space. The report is
as private as the labels it quotes, and its last line says so.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from datetime import date

from job_board.evaluation.marking import Expected, Marks, mark
from job_board.evaluation.ratings.figures import (
    GOOD,
    Compared,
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
from job_board.evaluation.ratings.labeled_set import STATES_NONE, LabeledPosting
from job_board.evaluation.ratings.runs import Outcomes, Plan, Rated
from job_board.evaluation.run_line import run_line
from job_board.evaluation.settings import MEASURED
from job_board.scoring.model import EFFORT, MAX_SCORE, MIN_SCORE, Rating
from job_board.scoring.prompt import INSTRUCTIONS
from job_board.text.number_with_noun import with_noun

FURTHEST_SHOWN = 10  # enough to see what they share; the count says how many more there are
_GOOD = f"{GOOD} or {MAX_SCORE}"
_PRIVATE = "This report quotes the file: keep it outside the repository too"
_ORDER = (
    "pairs with different labels that the fit puts in the same order,"
    f" a rating of {MIN_SCORE} last: "
)


def _printable(text: str) -> str:
    return "".join(each if each.isprintable() else " " for each in text)


def _percent(share: Share) -> str:
    # Cut, never rounded up, so only a share with nothing missing says 100%.
    # Multiplied before it is divided: 58 of 200 is 29, and 58 / 200 * 100 falls just under.
    half = ".5" if share.count % 1 else ""
    return f"{int(share.count)}{half} of {share.of} ({int(share.count * 100) // share.of}%)"


def _share(share: Share) -> str:
    return _percent(share) if share.of else "nothing to count"


def _beside_a_fixed_answer(
    ratings: Sequence[Compared], share: Callable[[Sequence[Compared]], Share]
) -> str:
    answer, fixed = best_fixed_answer(ratings, share)
    return f"{_share(share(ratings))}; always answering {answer} gives {int(fixed.count)}"


def _lean(lean: float) -> str:
    size = f"{abs(lean):.2f}"
    if size == "0.00":
        return "none"
    return f"{size} too {'high' if lean > 0 else 'low'}"


def _counted(counts: Counter[str]) -> str:
    return ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items()))


def _compared(plan: Plan, outcomes: Outcomes) -> list[Compared]:
    labels = {number: posting.label for number, posting in plan.labeled.numbered}
    return [
        Compared(each.number, each.run, labels[each.number], each.rating.score, each.rating.fit)
        for each in outcomes.rated
    ]


def _calls(plan: Plan, outcomes: Outcomes) -> list[str]:
    often = "" if plan.times == 1 else f" {plan.times} times"
    lines = [
        f"{with_noun(len(plan.labeled.postings), 'posting')} in the file,"
        f" {len(plan.to_rate)} to rate{often}:"
        f" {with_noun(outcomes.calls, 'call')} planned, {len(outcomes.rated)} rated"
    ]
    apart = [
        ("no rating in the answer (refusals are here)", outcomes.no_rating["unreadable"], ""),
        ("answer cut off", outcomes.no_rating["cut-off"], ""),
        ("request failed", outcomes.failed.total(), f" ({_counted(outcomes.failed)})"),
        ("never answered", outcomes.never_answered, ""),
    ]
    return lines + [f"  {name}: {count}{more}" for name, count, more in apart if count]


def _agreement(ratings: Sequence[Compared]) -> list[str]:
    distance, lean = mean_distance(ratings), mean_lean(ratings)
    if distance is None or lean is None:
        return ["Nothing was rated, so there is nothing to compare"]
    found, deserved = good_labels_found(ratings), good_ratings_deserved(ratings)
    over = f"on average over {with_noun(len(ratings), 'rating')}"
    lines = [
        "How far the ratings agree with the labels",
        f"  equal to the label:  {_beside_a_fixed_answer(ratings, equal)}",
        f"  within one of it:    {_beside_a_fixed_answer(ratings, within_one)}",
        f"  distance from it:    {distance:.2f} {over}",
        f"  lean:                {_lean(lean)} {over}",
        f"  labeled {_GOOD} and rated so:  {_share(found)}"
        + ("; the rest are leads missed" if found.count < found.of else ""),
        f"  rated {_GOOD} and labeled so:  {_share(deserved)}"
        + ("; the rest are time wasted" if deserved.count < deserved.of else ""),
        f"  {_ORDER}{_share(same_order(ratings))}",
    ]
    lacking = without_a_fit(ratings)
    if lacking == 1:
        lines.append("  1 rating has no fit, and stands in that order where its score does")
    elif lacking:
        lines.append(
            f"  {lacking} ratings have no fit, and stand in that order where their scores do"
        )
    return lines


def _movement(plan: Plan, ratings: Sequence[Compared]) -> list[str]:
    again = moved(ratings)
    if again is None:
        return []
    lines = ["", "How the ratings moved between runs"]
    for run in range(1, plan.times + 1):
        of_run = [each for each in ratings if each.run == run]
        lines.append(
            f"  run {run}: equal to the label {_share(equal(of_run))},"
            f" within one of it {_share(within_one(of_run))}"
        )
    lines.append(
        f"  given one score every time: {_share(again.same_score)};"
        f" the furthest moved by {again.furthest_score}"
    )
    if again.mean_fit is not None:
        lines.append(
            f"  fit moved by {again.mean_fit:.1f} on average"
            f" over {with_noun(again.with_two_fits, 'posting')},"
            f" by {again.furthest_fit} at most"
        )
    return lines


def _board_gives_pay(posting: LabeledPosting) -> bool:
    return bool(posting.pay_summary and posting.pay_summary.strip())


def _expected(posting: LabeledPosting) -> dict[str, Expected]:
    """What the file says of the posting's text, with None for what the text does not state."""
    expected: dict[str, Expected] = {}
    workplace, stated = posting.stated_workplace, posting.stated_pay
    if workplace is not None and posting.workplace is None:
        expected["workplace"] = None if workplace == STATES_NONE else workplace
    if stated is not None and not _board_gives_pay(posting):
        expected["pay"] = None if stated == STATES_NONE else (stated.low, stated.high)
    return expected


def _marks(expected: dict[str, Expected], rating: Rating) -> Marks:
    """What the rating read in the posting, against what the file says of it."""
    pay = (rating.posted_pay_low, rating.posted_pay_high)
    found = {"workplace": rating.workplace, "pay": None if pay == (None, None) else pay}
    return mark(expected, {name: found[name] for name in expected}, given=expected)


def _read_from_the_text(plan: Plan, outcomes: Outcomes) -> list[str]:
    postings = dict(plan.labeled.numbered)
    counts = {"workplace": Counter[str](), "pay": Counter[str]()}
    # Only a posting that states none can show something made up. With none such, a count of 0
    # would claim what nobody looked for.
    could_be_made_up = set[str]()
    for each in outcomes.rated:
        expected = _expected(postings[each.number])
        could_be_made_up.update(name for name, value in expected.items() if value is None)
        for name, outcome in _marks(expected, each.rating).outcomes.items():
            counts[name][outcome] += 1
    lines = [
        f"  {name}:  {_percent(Share(count['right'], count.total()))} right,"
        f" {count['wrong']} wrong, {count['missing']} missing"
        + (f", {count['guess']} made up" if name in could_be_made_up else "")
        for name, count in counts.items()
        if count
    ]
    asked = [postings[number] for number in plan.to_rate]
    workplaces = sum(posting.workplace is not None for posting in asked)
    pays = sum(_board_gives_pay(posting) for posting in asked)
    if workplaces or pays:
        lines.append(
            "  Where the job board gives them itself, nothing is marked:"
            f" workplace of {workplaces}, pay of {pays}"
        )
    return ["", "What the ratings read in the postings' text", *lines] if lines else []


def _named(posting: LabeledPosting) -> str:
    return _printable(f"{posting.title}, {posting.company}")


def _left_out(plan: Plan) -> list[str]:
    if not plan.left_out:
        return []
    postings = dict(plan.labeled.numbered)
    good = sum(postings[number].label >= GOOD for number in plan.left_out)
    return [
        "",
        "Left out before any rating, as the service leaves them out:"
        f" {len(plan.left_out)}, of which {good} labeled {_GOOD}",
        *(
            f"  posting {number}, labeled {postings[number].label}: {_named(postings[number])}"
            f" ({_printable(why)})"
            for number, why in plan.left_out.items()
        ),
    ]


def _furthest(plan: Plan, outcomes: Outcomes) -> list[str]:
    postings = dict(plan.labeled.numbered)
    ratings: dict[int, list[Rated]] = defaultdict(list)
    for each in outcomes.rated:
        ratings[each.number].append(each)

    def distance(rated: Rated) -> int:
        return abs(rated.rating.score - postings[rated.number].label)

    def mean(number: int) -> float:
        return sum(map(distance, ratings[number])) / len(ratings[number])

    apart = sorted(
        (number for number in ratings if mean(number)), key=lambda number: (-mean(number), number)
    )
    if not apart:
        return []
    lines = ["", "Furthest from their label"]
    for number in apart[:FURTHEST_SHOWN]:
        posting = postings[number]
        scores = ", ".join(str(each.rating.score) for each in ratings[number])
        lines.append(
            f"  posting {number}, labeled {posting.label}, rated {scores}: {_named(posting)}"
        )
        if posting.why:
            lines.append(f"    the label says: {_printable(posting.why)}")
        reason = max(ratings[number], key=distance).rating.reason
        lines.append(f"    the rating says: {_printable(reason)}")
    if len(apart) > FURTHEST_SHOWN:
        lines.append(f"  and {len(apart) - FURTHEST_SHOWN} more not equal to their label")
    return lines


def _tokens(outcomes: Outcomes) -> str:
    used = outcomes.tokens
    if used is None:
        return "Tokens: the answers named none"
    return (
        f"Tokens: {used.read:,} read ({used.cached:,} of them from the cache),"
        f" {used.written:,} written"
    )


def agreement(plan: Plan, outcomes: Outcomes) -> str:
    """The whole report, of a run that finished or of one cut short."""
    ratings = _compared(plan, outcomes)
    about = [_printable(plan.labeled.about), ""] if plan.labeled.about else []
    return "\n".join(
        [
            run_line(MEASURED.model, EFFORT, INSTRUCTIONS, date.today()),
            *about,
            *_calls(plan, outcomes),
            "",
            *_agreement(ratings),
            *_movement(plan, ratings),
            *_read_from_the_text(plan, outcomes),
            *_left_out(plan),
            *_furthest(plan, outcomes),
            "",
            _tokens(outcomes),
            _PRIVATE,
        ]
    )
