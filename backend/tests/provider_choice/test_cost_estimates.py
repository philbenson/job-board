"""What a key is likely to be billed, worked out a second time, one line of a bill at a time."""

import json
from dataclasses import fields
from decimal import Decimal

import pytest

from job_board.briefs.draft import Draft
from job_board.briefs.prompt import INSTRUCTIONS as BRIEF_INSTRUCTIONS
from job_board.interview.prompt import INSTRUCTIONS as INTERVIEW_INSTRUCTIONS
from job_board.interview.tools import TOOLS as INTERVIEW_TOOLS
from job_board.postings.posting_text import MAX_POSTING_TEXT_CHARACTERS, MAX_POSTING_TO_WRITE_FROM
from job_board.profiles import sections as limits
from job_board.profiles.profile import Profile
from job_board.profiles.profile_text import profile_text
from job_board.provider_choice.cost_estimates import (
    LONGEST_PROFILE_CHARACTERS,
    Estimates,
    estimates,
)
from job_board.providers.named import PROVIDERS
from job_board.providers.provider import Provider
from job_board.questions.prompt import INSTRUCTIONS as QUESTION_INSTRUCTIONS
from job_board.questions.tools import TOOLS as QUESTION_TOOLS
from job_board.scoring.model import Rating
from job_board.scoring.prompt import INSTRUCTIONS as RATING_INSTRUCTIONS
from job_board.table_codes import PURPOSES, Purpose
from job_board.tailoring.draft import Draft as ResumeDraft
from job_board.tailoring.prompt import INSTRUCTIONS as TAILORING_INSTRUCTIONS

EACH_PROVIDER = pytest.mark.parametrize("provider", PROVIDERS.values(), ids=PROVIDERS)

# What the page for getting a key is told of each use of it: what it mostly costs,
# and the most it can where that differs.
ESTIMATES_OF: dict[Purpose, set[str]] = {
    "scoring": {"hundred_ratings", "longest_day"},
    "interview": {"interview"},
    "questions": {"question", "longest_question"},
    "briefs": {"brief", "longest_brief"},
    "resumes": {"tailored_resume", "longest_tailored_resume"},
}


class Bill:
    """The lines of one bill, in US cents."""

    def __init__(self, provider: Provider) -> None:
        self.provider = provider
        self.price = provider.prices[provider.model]
        self.cents = Decimal(0)

    def tokens(self, *sent: object) -> Decimal:
        """Of texts, of tools and forms as they are written, and of a number of characters."""
        characters = sum(
            text
            if isinstance(text, int)
            else len(text if isinstance(text, str) else json.dumps(text))
            for text in sent
        )
        return Decimal(characters) / self.provider.characters_a_token

    def _add(self, tokens: Decimal | int, dollars_a_million: Decimal) -> None:
        self.cents += tokens * dollars_a_million / 1_000_000 * 100

    def opening(self, tokens: Decimal, *, sent_before: bool) -> None:
        if not self.provider.reads_an_opening_back:
            self._add(tokens, self.price.input)
        else:
            self._add(tokens, self.price.cache_read if sent_before else self.price.cache_write)

    def reads(self, tokens: Decimal | int) -> None:
        self._add(tokens, self.price.input)

    def writes(self, tokens: int) -> None:
        self._add(tokens, self.price.output)


def _each(most: int, length: int) -> list[str]:
    """As many texts as a list may hold, each as long as it may be and unlike the others."""
    return [f"{number:x<{length}}" for number in range(most)]


def test_the_longest_profile_is_one_with_every_section_at_its_limits() -> None:
    longest = Profile(
        target_titles=_each(limits.MAX_TARGET_TITLES, limits.MAX_TITLE_LENGTH),
        title_range=limits.TitleRange(
            nearby_titles=_each(limits.MAX_NEARBY_TITLES, limits.MAX_TITLE_LENGTH),
            lower_level_ok=False,
        ),
        places=limits.Places(
            remote_ok=False,
            offices=[
                limits.Office(city=city, days_a_week=2)  # more words than on site
                for city in _each(limits.MAX_OFFICES, limits.MAX_CITY_LENGTH)
            ],
            states=sorted(limits.US_STATES),
            will_relocate=False,
            relocate_for=_each(limits.MAX_RELOCATE_FOR, limits.MAX_COMPANY_LENGTH),
        ),
        pay=limits.Pay(floor_usd=limits.MAX_PAY_USD, ask_usd=limits.MAX_PAY_USD),
        skills=limits.Skills(
            skills=[
                limits.Skill(name=name, years=0)  # said as "under a year"
                for name in _each(limits.MAX_SKILLS, limits.MAX_SKILL_LENGTH)
            ]
        ),
        gaps=limits.Gaps(
            apply_with=_each(limits.MAX_GAPS, limits.MAX_GAP_LENGTH),
            trade_offs=_each(limits.MAX_GAPS, limits.MAX_GAP_LENGTH),
        ),
        deal_breakers=limits.DealBreakers(
            industries=_each(limits.MAX_INDUSTRIES, limits.MAX_INDUSTRY_LENGTH),
            company_sizes=list(limits.COMPANY_SIZES),
            no_agencies=True,
        ),
        companies=limits.Companies(
            watch=_each(limits.MAX_WATCHED, limits.MAX_COMPANY_LENGTH),
            applied=[
                limits.Application(company=company, title=title)
                for company, title in zip(
                    _each(limits.MAX_APPLIED, limits.MAX_COMPANY_LENGTH),
                    _each(limits.MAX_APPLIED, limits.MAX_TITLE_LENGTH),
                    strict=True,
                )
            ],
        ),
        own_rules=limits.OwnRules(rules=_each(limits.MAX_RULES, limits.MAX_RULE_LENGTH)),
    )

    assert longest.model_fields_set == Profile.model_fields.keys()  # a new section is set here too
    assert len(profile_text(longest)) == LONGEST_PROFILE_CHARACTERS


@EACH_PROVIDER
def test_a_hundred_ratings_keep_the_opening_through_each_run_of_25(provider: Provider) -> None:
    bill = Bill(provider)
    # A rating is asked for with no tools, so nothing is added for them.
    opening = bill.tokens(RATING_INSTRUCTIONS, Rating.model_json_schema(), 1_600)
    for posting in range(100):
        bill.opening(opening, sent_before=posting % 25 != 0)
        bill.reads(bill.tokens(MAX_POSTING_TEXT_CHARACTERS))
        bill.writes(1_000)

    assert estimates(provider).hundred_ratings == pytest.approx(bill.cents)


@EACH_PROVIDER
def test_each_request_of_an_interview_sends_everything_said_so_far(provider: Provider) -> None:
    bill = Bill(provider)
    opening = provider.tool_tokens + bill.tokens(INTERVIEW_INSTRUCTIONS, INTERVIEW_TOOLS, 7_500)
    for before in range(30):
        # Someone who takes long over each of 13 answers finds nothing kept.
        bill.opening(opening, sent_before=before > 13)
        bill.reads(bill.tokens(1_000) + before * 500 + bill.tokens(4_000) * before / 30)
        bill.writes(500)

    assert estimates(provider).interview == pytest.approx(bill.cents)


@EACH_PROVIDER
def test_a_question_sends_again_all_that_was_read_and_answered_before(provider: Provider) -> None:
    def asked(requests: int, read_characters: int, reply_tokens: int) -> Decimal:
        bill = Bill(provider)
        opening = provider.tool_tokens + bill.tokens(QUESTION_INSTRUCTIONS, QUESTION_TOOLS)
        for before in range(requests):
            bill.opening(opening, sent_before=before > 0)
            # All that is read is read after the first request.
            bill.reads(before * reply_tokens + (bill.tokens(read_characters) if before else 0))
            bill.writes(reply_tokens)
        return bill.cents

    figures = estimates(provider)
    assert figures.question == pytest.approx(asked(3, 12_000, 400))
    assert figures.longest_question == pytest.approx(asked(6, 60_000, 3_000))


@EACH_PROVIDER
def test_a_brief_is_one_request_with_the_posting_the_profile_and_the_resume(
    provider: Provider,
) -> None:
    def written(profile: int, resume: int, posting: int, reply_tokens: int) -> Decimal:
        bill = Bill(provider)
        opening = bill.tokens(BRIEF_INSTRUCTIONS, Draft.model_json_schema())
        bill.opening(opening, sent_before=False)
        for text in (profile, resume, posting):
            bill.reads(bill.tokens(text))
        bill.writes(reply_tokens)
        return bill.cents

    figures = estimates(provider)
    assert figures.brief == pytest.approx(written(1_600, 7_500, MAX_POSTING_TEXT_CHARACTERS, 3_500))
    assert figures.longest_brief == pytest.approx(
        written(LONGEST_PROFILE_CHARACTERS, 15_000, MAX_POSTING_TO_WRITE_FROM, 8_000)
    )


@EACH_PROVIDER
def test_a_tailored_resume_is_one_request_with_the_posting_and_the_resume(
    provider: Provider,
) -> None:
    def tailored(resume: int, posting: int, reply_tokens: int) -> Decimal:
        bill = Bill(provider)
        opening = bill.tokens(TAILORING_INSTRUCTIONS, ResumeDraft.model_json_schema())
        bill.opening(opening, sent_before=False)
        for text in (resume, posting):
            bill.reads(bill.tokens(text))
        bill.writes(reply_tokens)
        return bill.cents

    figures = estimates(provider)
    assert figures.tailored_resume == pytest.approx(
        tailored(7_500, MAX_POSTING_TEXT_CHARACTERS, 5_000)
    )
    assert figures.longest_tailored_resume == pytest.approx(
        tailored(15_000, MAX_POSTING_TO_WRITE_FROM, 12_000)
    )


@EACH_PROVIDER
def test_the_longest_day_reads_nothing_back_and_has_everything_at_its_longest(
    provider: Provider,
) -> None:
    bill = Bill(provider)
    for _ in range(100):
        opening = bill.tokens(
            RATING_INSTRUCTIONS, Rating.model_json_schema(), LONGEST_PROFILE_CHARACTERS
        )
        bill.opening(opening, sent_before=False)
        bill.reads(bill.tokens(MAX_POSTING_TEXT_CHARACTERS))
        bill.writes(5_120)

    assert estimates(provider).longest_day == pytest.approx(bill.cents)


def test_everything_a_key_is_used_for_has_its_estimates() -> None:
    assert set(ESTIMATES_OF) == set(PURPOSES)
    assert {field.name for field in fields(Estimates)} == set().union(*ESTIMATES_OF.values())


@pytest.mark.parametrize(
    ("code", "cents"),
    [
        ("anthropic", (330, 190, 8, 100, 10, 30, 13, 31, 2_120)),
        ("openai", (143, 82, 3, 42, 5, 13, 6, 14, 880)),
        ("google", (260, 140, 5, 66, 7, 19, 9, 21, 1_225)),
    ],
)
def test_they_are_about_what_they_were_by_hand(code: str, cents: tuple[int, ...]) -> None:
    """A slip that both workings share, such as one in the units, is far outside the tenth."""
    figures = estimates(PROVIDERS[code])
    assert (
        figures.hundred_ratings,
        figures.interview,
        figures.question,
        figures.longest_question,
        figures.brief,
        figures.longest_brief,
        figures.tailored_resume,
        figures.longest_tailored_resume,
        figures.longest_day,
    ) == pytest.approx(cents, rel=0.1, abs=1)
