"""What one brief may take, and one person in a day.

With the dearest of the providers, Anthropic, and with all its text in English, a brief
costs at most about 30 cents, so $3.00 for all those of a day: a reply of MAX_TOKENS (16
cents), and a resume, a posting and a profile that each fill every limit they have (14
cents). With a resume of two pages and a profile of the usual length it is about 10 cents.
``provider_choice/cost_estimates.py`` works both out for each provider.
"""

from datetime import timedelta

from job_board.briefs.model import reply_seconds
from job_board.providers.named import PROVIDERS
from job_board.usage.counting import WRITE_SECONDS

# In any 24 hours, failed ones too, since they may have been paid for. As many jobs as
# a person prepares for in a day, with some to write again.
BRIEFS_A_DAY = 10

# One reply at its slowest, and the count of what it came to. The slowest provider's, since
# which runs have died is told before it is known whose key any was on. No longer, since a
# person whose run died can ask for no other until it would have been over.
RUN_SECONDS = max(reply_seconds(provider) for provider in PROVIDERS.values()) + WRITE_SECONDS
# An unfinished brief older than this has no run left to end it: its process died, or
# its end could not be written. The minute more is for the start of a run and the writing
# of its end.
STALE_AFTER = timedelta(seconds=RUN_SECONDS + 60)
