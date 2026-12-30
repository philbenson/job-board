"""The endings that name a kind of company and not the company, such as "Inc." and "GmbH".

PostgreSQL and Python both read the pattern. ``models`` puts it in a stored column,
the key that two postings of one job share, so a change here needs a migration that
builds the column again.
"""

BREAKS = r"\s,.\-_()"
# For lower case text. Each ending needs a break before it, so a company called "Co"
# keeps its name.
ENDINGS = (
    rf"([{BREAKS}]+(inc|incorporated|l\.?l\.?c|l\.?l\.?p|ltd|limited|pty|corp|corporation"
    rf"|co|company|plc|gmbh))+[{BREAKS}]*$"
)
