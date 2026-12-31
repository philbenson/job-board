"""What one question may take, and one person in a day.

With the dearest of the providers, Anthropic, a question in English costs at most about
$1, so $20 for all those of a day: six replies of MAX_TOKENS each ($0.36), all that the
tools may give sent with every request after the first ($0.44), and each reply sent again
with those after it ($0.18). Postings in Chinese, Japanese or Korean, where a character is
often about a token, can take a question to some $1.70. A question answered from a list of
leads takes two or three short replies, which come to 5 or 10 cents.
``provider_choice/cost_estimates.py`` works out the English ones for each provider.
"""

from datetime import timedelta

from job_board.providers.provider import Provider
from job_board.questions.model import reply_seconds
from job_board.usage.counting import WRITE_SECONDS

# In any 24 hours, failed ones too, since they may have been paid for. More than a person
# working through their leads asks, and few enough that they would not regret a day of the
# dearest questions.
QUESTIONS_A_DAY = 20
MAX_QUESTION_LENGTH = 500  # characters: a few sentences, since the leads are not pasted in

# Requests to the model for one question: look, read, look again, and answer, with two to
# spare for a search that found nothing.
MODEL_CALLS = 6
# What all tools of one question may give, with the job it is about: some 22,000 tokens,
# five or six whole postings beside a list or two, or three with the longest notes that a
# person can keep beside them. Every later request sends it again.
MAX_TEXT_READ = 60_000

# Three replies at their slowest, 459 seconds with any provider here, and 21 for what the
# tools read. A request is the last once less than two replies' time is left, so with a
# provider that answers at a crawl the third is; at its ordinary speed all six fit. No
# longer, since a person whose run died can ask nothing until it would have been over.
RUN_SECONDS = 480.0
# An unfinished question older than this has no run left to end it: its process died, or
# its end could not be written. The minute more is for the start of a run and the writing
# of its end.
STALE_AFTER = timedelta(seconds=RUN_SECONDS + 60)


def call_seconds(provider: Provider) -> float:
    """The longest one reply and the count of what it came to may take."""
    return reply_seconds(provider) + WRITE_SECONDS
