"""What one tailored resume may take, and one person in a day: every limit, with its reason.

About the most one can cost, for text in English, with the dearest of the providers,
Anthropic, at 2.7 characters a token: 31 cents, so $3.10 for all of a day's. That takes a
reply of MAX_TOKENS (24 cents), and a resume and a posting that each fill every limit they
have, some 45,000 characters with the instructions (7 cents). For a resume of two pages,
it is about 13 cents. ``provider_choice/cost_estimates.py`` works both out for each provider.
"""

from datetime import timedelta

from job_board.providers.named import PROVIDERS
from job_board.tailoring.model import reply_seconds
from job_board.usage.counting import WRITE_SECONDS

# In any 24 hours, failed ones too, since they may have been paid for. As many jobs as a
# person applies to with care in a day, each written for once, with some to write again.
RESUMES_A_DAY = 10

# Reading a whole reply against the resume takes well under a second: 0.2 for 60 lines. What
# takes longest is reading the lines that a written one rests on, once for each set of them. So
# the worst is a resume in lines of 1,000 characters and a reply of MAX_LINES short lines, each
# on three others of those. That took 9 seconds with ordinary sentences, 11 with titles alone
# and 24 with lone digits. Lines of nothing but ",11" took 33 to 41, longer than is allowed
# here, and are left so: only a resume made up for it holds them. Measured on a laptop on
# 2026-12-25.
CHECK_SECONDS = 30
# The whole of a run: one reply at its slowest, its reading, and the count of what it came
# to. One figure for every provider, the slowest one's, as for a brief. No longer, since a
# person whose run died can ask for no other until it would have been over.
RUN_SECONDS = (
    max(reply_seconds(provider) for provider in PROVIDERS.values()) + CHECK_SECONDS + WRITE_SECONDS
)
# An unfinished one older than this has no run left to end it: its process died, or its
# end could not be written. The minute over RUN_SECONDS is for the start of a run and the
# writing of its end.
STALE_AFTER = timedelta(seconds=RUN_SECONDS + 60)
