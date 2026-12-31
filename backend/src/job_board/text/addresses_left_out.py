"""What a person wrote, as a model may be given it: without the web addresses in the words.

Only an address whose beginning tells it from the words is taken out. ``web_address`` holds the
other rule, of an address given in a field of its own, which goes to no model.
"""

import re

from job_board.text.unseen_characters import as_seen

# An address is known by its scheme or by "www.". One written with neither stays, since people write
# "Node.js/React" far more often. An address ends at the first letter that is not a plain English
# one, since the next sentence can follow with no space, as in Chinese. A browser copies such a
# letter in an address as "%" and digits. The signs that close a sentence are left to it.
_ADDRESS = re.compile(
    r"""(?:https?:|[a-z][a-z0-9+.-]{0,19}://|(?<![a-z0-9])www\.)[!-~]+(?<![].,;:!?'")}>])""",
    re.IGNORECASE,
)


def given_words(words: str) -> str:
    """The person's words as they see them, since they may have copied some from an employer,
    but for each address that ``_ADDRESS`` can tell.
    """
    return _ADDRESS.sub("(web address left out)", as_seen(words))
