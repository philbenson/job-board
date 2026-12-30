"""What one question may take, and one person in a day: every limit, with its reason.

About the most a question can cost, for text in English, with the dearest of the
providers, Anthropic, at 2.7 characters a token: $1, so $20 for all the questions of a
day. That takes six replies of MAX_TOKENS each ($0.36), all that the tools may give
read by the first of them and sent again with every later request ($0.44), and each
reply sent again with those after it ($0.18). Postings in Chinese, Japanese or Korean,
where a character is often about a token, can take a question to some $1.70. The
provider is asked to keep the instructions and the tools, which come to a few cents
without that, and nothing after them. A question answered from a list of leads takes
two or three short replies, which come to 5 or 10 cents.
``provider_choice/cost_estimates.py`` works both out for each provider.
"""

from datetime import timedelta

from job_board.providers.provider import Provider
from job_board.questions.model import reply_seconds
from job_board.usage.counting import WRITE_SECONDS

# In any 24 hours, failed ones too, since they may have been paid for. More than a
# person working through their leads asks, and few enough that a day of the dearest
# questions stays near what they would notice, not what they would regret.
QUESTIONS_A_DAY = 20
MAX_QUESTION_LENGTH = 500  # characters: a few sentences, since the leads are not pasted in

# Requests to the model for one question: look, read, look again, and answer, with two
# to spare for a search that found nothing. The last can call no tool, so that what was
# paid for ends in an answer.
MODEL_CALLS = 6
# What all tools of one question may give, with the job it is about: some 22,000 tokens,
# five or six whole postings beside a list or two. Every later request sends it again.
MAX_TEXT_READ = 60_000

# The whole of a run: three replies at their slowest, 459 seconds with any provider
# here, and 21 for what the tools read. A request is the last once less than two
# replies' time is left, so with a provider that answers at a crawl the third is, and
# ends in an answer; at its ordinary speed all six fit. No longer than that, since a
# person whose run died can ask nothing until it would have been over.
RUN_SECONDS = 480.0
# An unfinished question older than this has no run left to end it: its process died,
# or its end could not be written. The minute over RUN_SECONDS is for the start of a
# run and the writing of its end.
STALE_AFTER = timedelta(seconds=RUN_SECONDS + 60)


def call_seconds(provider: Provider) -> float:
    """The longest one reply and the count of what it came to may take."""
    return reply_seconds(provider) + WRITE_SECONDS
