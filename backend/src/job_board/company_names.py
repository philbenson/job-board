"""The endings that name a kind of company and not the company, such as "Inc." and "GmbH".

One pattern for PostgreSQL, where ``models`` puts it in the key two postings of
one job share, and for Python, where ``job_search.places`` reads the companies a
person would move for. The key is a stored column, so a change here needs a
migration that builds it again.
"""

BREAKS = r"\s,.\-_()"  # what may stand before an ending and after it
# Over lower case text, each ending after a break, so a company called "Co"
# keeps its name.
ENDINGS = (
    rf"([{BREAKS}]+(inc|incorporated|l\.?l\.?c|l\.?l\.?p|ltd|limited|pty|corp|corporation"
    rf"|co|company|plc|gmbh))+[{BREAKS}]*$"
)
