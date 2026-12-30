"""Which language a person's own text is in, as far as the check of a tailored resume asks.

It asks only whether that is English, whose numbers, titles and names the check can read. What
it cannot tell for English is another language, so that one nobody wrote a list of words for
is held to its own words like the rest.
"""

from collections.abc import Sequence

from job_board.tailoring.word_lists import (
    ENGLISH_WORDS,
    SAID_ANYWHERE,
    TITLE_WORDS,
    WORDS_OF_OTHER_LANGUAGES,
    is_a_form_of_a_verb,
    may_open_a_line,
)
from job_board.tailoring.wording import words_of
from job_board.text.plain_words import plain

# About one in four of the words in small letters of an English resume is an "and", an "of" or
# another such. Other languages have a few that look like one, as Polish has "to".
LEAST_SMALL_WORDS = 1 / 20
# A list of titles and skills may have none. It is told by how many of its words are those of
# any resume, its headings too, and by having no letter that English has not.
LEAST_KNOWN_WORDS = 3 / 10


def is_in_english(resume: Sequence[str]) -> bool:
    """Whether the whole resume is, which a line of it alone may be too short to tell."""
    words = [word for line in resume for word in words_of(line)]
    unaccented = [plain(word, keep_case=True) for word in words]
    # "Testing" and "Consulting" are German too, so a verb that ends so tells nothing here.
    if english_over_others([word for word in unaccented if not word.endswith("ing")]) < 0:
        return False
    in_small_letters = [word for word in words if word == word.casefold() and word.isalpha()]
    small_words = sum(word in ENGLISH_WORDS for word in in_small_letters)
    if small_words > LEAST_SMALL_WORDS * len(in_small_letters):
        return True
    known = sum(_may_be_in_any_english_resume(word.casefold()) for word in words)
    others = [word for word in in_small_letters if not _may_be_in_any_english_resume(word)]
    return known > LEAST_KNOWN_WORDS * (known + len(others)) and all(map(str.isascii, others))


def english_over_others(words: list[str]) -> int:
    """How many words more are English. The "Sur" of "Banco del Sur" is a name, and no word."""
    return sum(
        (word.casefold() in ENGLISH_WORDS or is_a_form_of_a_verb(word.casefold()))
        - (word in WORDS_OF_OTHER_LANGUAGES)
        for word in words
    )


def _may_be_in_any_english_resume(word: str) -> bool:
    return word in SAID_ANYWHERE or word in TITLE_WORDS or may_open_a_line(word)
