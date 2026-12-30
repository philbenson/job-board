"""What a person's key is likely to be billed, from what this service sends and what is charged.

An estimate and never a promise: nothing here is measured from a real bill, and
each guess is named as one. In none of the figures: what the providers' modules
say is in none of their prices, a request that got no answer and may be billed,
and a language that takes more tokens than English does.

The instructions, the tools and the limits are the service's own, read from the
modules that send them. The lengths of what a person writes are not: they were
measured by hand on December 24, 2026, so a wider limit on a profile leaves
them behind.
"""

import json
from dataclasses import dataclass
from decimal import Decimal

from job_board.briefs.draft import Draft
from job_board.briefs.model import MAX_TOKENS as LONGEST_BRIEF_REPLY
from job_board.briefs.prompt import INSTRUCTIONS as BRIEF_INSTRUCTIONS
from job_board.interview.prompt import INSTRUCTIONS as INTERVIEW_INSTRUCTIONS
from job_board.interview.tools import TOOLS as INTERVIEW_TOOLS
from job_board.postings.posting_text import MAX_POSTING_TEXT_CHARACTERS, MAX_POSTING_TO_WRITE_FROM
from job_board.providers.provider import Provider
from job_board.questions import limits, prompt, tools
from job_board.questions.model import MAX_TOKENS as LONGEST_QUESTION_REPLY
from job_board.resumes.text_rules import MAX_RESUME_TEXT_LENGTH
from job_board.scoring.batch import BATCH_SIZE
from job_board.scoring.daily_limit import DAILY_LIMIT
from job_board.scoring.model import MAX_TOKENS as LONGEST_RATING_REPLY
from job_board.scoring.model import Rating
from job_board.scoring.prompt import INSTRUCTIONS as RATING_INSTRUCTIONS
from job_board.tailoring.draft import Draft as ResumeDraft
from job_board.tailoring.model import MAX_TOKENS as LONGEST_TAILORING_REPLY
from job_board.tailoring.prompt import INSTRUCTIONS as TAILORING_INSTRUCTIONS

# The opening of each request, which is the same from one to the next: the
# instructions, with the form the reply is asked for in, or with the tools.
RATING_OPENING = len(RATING_INSTRUCTIONS) + len(json.dumps(Rating.model_json_schema()))
INTERVIEW_OPENING = len(INTERVIEW_INSTRUCTIONS) + len(json.dumps(list(INTERVIEW_TOOLS)))
QUESTION_OPENING = len(prompt.INSTRUCTIONS) + len(json.dumps(list(tools.TOOLS)))
BRIEF_OPENING = len(BRIEF_INSTRUCTIONS) + len(json.dumps(Draft.model_json_schema()))
TAILORING_OPENING = len(TAILORING_INSTRUCTIONS) + len(json.dumps(ResumeDraft.model_json_schema()))

# A filled-in profile as a model is sent it, and one with every section as long as it can be.
PROFILE_CHARACTERS = 1_600
LONGEST_PROFILE_CHARACTERS = 48_547
RATING_REPLY_TOKENS = 1_000  # a guess: its own words, and short thinking before them

RESUME_CHARACTERS = 7_500  # a dense one of two pages, which an interview keeps with its opening
FIRST_PROFILE_CHARACTERS = 1_000  # the profile as it stands, said at the opening
# Guesses: how often the person answers and how much they type, how often the
# model is asked, and what it thinks and says each time.
ANSWERS = 13
ANSWER_CHARACTERS = 4_000  # all of them together
INTERVIEW_REQUESTS = 30
INTERVIEW_REPLY_TOKENS = 500


@dataclass(frozen=True)
class _Question:
    requests: int
    read_characters: int  # what the tools find
    reply_tokens: int


_MOST_QUESTIONS = _Question(requests=3, read_characters=12_000, reply_tokens=400)  # a guess
_LONGEST_QUESTION = _Question(limits.MODEL_CALLS, limits.MAX_TEXT_READ, LONGEST_QUESTION_REPLY)


@dataclass(frozen=True)
class _Writing:
    """Something written about one job, in one request."""

    opening: int
    read_characters: int  # the posting too, which is as long as a rating reads it for most
    reply_tokens: int


# A guess at the reply: some 1,500 tokens of its own lines, and the thinking before them.
_MOST_BRIEFS = _Writing(
    BRIEF_OPENING, PROFILE_CHARACTERS + RESUME_CHARACTERS + MAX_POSTING_TEXT_CHARACTERS, 3_500
)
_LONGEST_BRIEF = _Writing(
    BRIEF_OPENING,
    LONGEST_PROFILE_CHARACTERS + MAX_RESUME_TEXT_LENGTH + MAX_POSTING_TO_WRITE_FROM,
    LONGEST_BRIEF_REPLY,
)
# A guess at the reply: most of the resume again, each line with where it is from, which is
# some 3,000 tokens, and the thinking before them. The numbers its lines are sent with are
# in neither: they come to a few hundred characters.
_MOST_RESUMES = _Writing(TAILORING_OPENING, RESUME_CHARACTERS + MAX_POSTING_TEXT_CHARACTERS, 5_000)
_LONGEST_RESUME = _Writing(
    TAILORING_OPENING, MAX_RESUME_TEXT_LENGTH + MAX_POSTING_TO_WRITE_FROM, LONGEST_TAILORING_REPLY
)


@dataclass(frozen=True)
class Estimates:
    """In US cents, unrounded, and known far less well than that says."""

    hundred_ratings: Decimal
    interview: Decimal
    question: Decimal  # as most of them are
    longest_question: Decimal
    brief: Decimal  # as most of them are
    longest_brief: Decimal
    tailored_resume: Decimal  # as most of them are
    longest_tailored_resume: Decimal
    # A day's ratings with English at its longest everywhere, and nothing read back.
    longest_day: Decimal


def estimates(provider: Provider) -> Estimates:
    return Estimates(
        hundred_ratings=_hundred_ratings(provider),
        interview=_interview(provider),
        question=_question(provider, _MOST_QUESTIONS),
        longest_question=_question(provider, _LONGEST_QUESTION),
        brief=_writing(provider, _MOST_BRIEFS),
        longest_brief=_writing(provider, _LONGEST_BRIEF),
        tailored_resume=_writing(provider, _MOST_RESUMES),
        longest_tailored_resume=_writing(provider, _LONGEST_RESUME),
        longest_day=_longest_day(provider),
    )


def _tokens(provider: Provider, characters: int) -> Decimal:
    return characters / provider.characters_a_token


def _cents(
    provider: Provider, *, first: Decimal, again: Decimal, rest: Decimal, written: Decimal
) -> Decimal:
    """``first`` and ``again`` are the tokens of an opening, sent anew and sent after another."""
    price = provider.prices[provider.model]
    if provider.reads_an_opening_back:
        opening = first * price.cache_write + again * price.cache_read
    else:
        opening = (first + again) * price.input
    return (opening + rest * price.input + written * price.output) / 10_000


def _hundred_ratings(provider: Provider) -> Decimal:
    """The opening is kept once for each run, and read back for the rest of it."""
    opening = _tokens(provider, RATING_OPENING + PROFILE_CHARACTERS)
    runs = Decimal(100) / BATCH_SIZE
    return _cents(
        provider,
        first=runs * opening,
        again=(100 - runs) * opening,
        rest=100 * _tokens(provider, MAX_POSTING_TEXT_CHARACTERS),
        written=Decimal(100 * RATING_REPLY_TOKENS),
    )


def _interview(provider: Provider) -> Decimal:
    """Each request sends all that was said before it, at the full price.

    The opening is counted as sent anew at the start and after each answer, as for
    a person who takes longer over every one than a provider keeps it.
    """
    opening = provider.tool_tokens + _tokens(provider, INTERVIEW_OPENING + RESUME_CHARACTERS)
    # The replies, and the answers, that a request sends back, halfway through.
    replies_before = Decimal(INTERVIEW_REQUESTS - 1) / 2
    said_before = (
        _tokens(provider, FIRST_PROFILE_CHARACTERS)
        + replies_before * INTERVIEW_REPLY_TOKENS
        + _tokens(provider, ANSWER_CHARACTERS) * replies_before / INTERVIEW_REQUESTS
    )
    return _cents(
        provider,
        first=(1 + ANSWERS) * opening,
        again=(INTERVIEW_REQUESTS - 1 - ANSWERS) * opening,
        rest=INTERVIEW_REQUESTS * said_before,
        written=Decimal(INTERVIEW_REQUESTS * INTERVIEW_REPLY_TOKENS),
    )


def _question(provider: Provider, asked: _Question) -> Decimal:
    """All that is read is counted as read at once, after the first request.

    Each later one sends it again, and the replies before it, at the full price.
    """
    opening = provider.tool_tokens + _tokens(provider, QUESTION_OPENING)
    later = asked.requests - 1
    replies_before = Decimal(asked.requests) / 2 * asked.reply_tokens  # of a later one, on average
    return _cents(
        provider,
        first=opening,
        again=later * opening,
        rest=later * (_tokens(provider, asked.read_characters) + replies_before),
        written=Decimal(asked.requests * asked.reply_tokens),
    )


def _writing(provider: Provider, asked: _Writing) -> Decimal:
    """One request, its opening counted as sent anew, since few follow at once on another."""
    return _cents(
        provider,
        first=_tokens(provider, asked.opening),
        again=Decimal(0),
        rest=_tokens(provider, asked.read_characters),
        written=Decimal(asked.reply_tokens),
    )


def _longest_day(provider: Provider) -> Decimal:
    return _cents(
        provider,
        first=DAILY_LIMIT * _tokens(provider, RATING_OPENING + LONGEST_PROFILE_CHARACTERS),
        again=Decimal(0),
        rest=DAILY_LIMIT * _tokens(provider, MAX_POSTING_TEXT_CHARACTERS),
        written=Decimal(DAILY_LIMIT * LONGEST_RATING_REPLY),
    )
