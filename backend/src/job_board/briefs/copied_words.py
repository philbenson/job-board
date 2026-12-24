"""Whether words a model says it copied from a person's resume or profile are there.

A brief says where a person fits a job and gives the line it rests on. This is the
plain check that the line is theirs, so that what they lack is not written up as
something they have on the word of the model alone.

It is a check of the words, not of what is made of them: "no experience with Go" holds
the words "experience with Go". The page shows the words beside what is made of them,
and the person judges.
"""

import re
import unicodedata
from typing import Literal

from job_board.profiles import Profile
from job_board.scoring.profile_text import profile_text

Source = Literal["resume", "profile"]

# Left out before a comparison: accents, once split off, and invisible characters.
_DROPPED = {"Mn", "Cf"}
# Every kind of quotation mark, and the marks written for one, read as the plain apostrophe.
_QUOTES = str.maketrans(
    dict.fromkeys('"`\u00b4\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u2032\u2033', "'")
)
# What a model may put around words it copied. A full stop before them is the start of a
# name, such as .NET, unless there are several, which stand for words left out.
_AROUND = re.compile(r"^(?:[\s'\-*•·(\[]|\.{2,})+|[\s'.,;:!?)\]]+$")


def own_lines(profile: Profile) -> str:
    """The lines of the profile a fit may rest on, as the model is sent them.

    Never a heading, which is this service's own, nor a line of the sections on what
    the person lacks, refuses or applied to: a fit resting on those would be false.
    """
    says_what_they_bring = profile.model_copy(
        update={"gaps": None, "deal_breakers": None, "companies": None}
    )
    lines = profile_text(says_what_they_bring).splitlines()
    return "\n".join(line for line in lines if line.startswith("- ") or not line.endswith(":"))


def _folded(text: str) -> str:
    """The text without case, accents, what is invisible, or its kinds of dash, quote and space."""
    kept: list[str] = []
    for character in unicodedata.normalize("NFKD", text.translate(_QUOTES)).casefold():
        category = unicodedata.category(character)
        if category not in _DROPPED:
            kept.append("-" if category == "Pd" else character)
    return " ".join("".join(kept).split())


def _holds(text: str, words: str) -> bool:
    """Whether ``text`` holds the words, whole.

    So ``Java`` is not found in ``JavaScript``, ``C`` in ``C++``, or ``5M`` in ``$3.5M``.
    """
    before = r"(?<![\w+#])(?<!\d[.,])" if re.match(r"[\w+#]", words) else ""
    after = r"(?![\w+#])(?![.,]\d)" if re.search(r"[\w+#]$", words) else ""
    return re.search(before + re.escape(words) + after, text) is not None


def copied_from(words: str, resume: str, profile: str) -> Source | None:
    """Which of the two the words were copied from, the resume first, or None for neither."""
    bare = _AROUND.sub("", _folded(words))
    if not any(character.isalnum() for character in bare):
        return None  # nothing, which every text holds
    if _holds(_folded(resume), bare):
        return "resume"
    return "profile" if _holds(_folded(profile), bare) else None
