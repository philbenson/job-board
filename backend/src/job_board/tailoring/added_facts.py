"""What a line written for a tailored resume says that the person's own text does not.

This is the rule the whole feature rests on: a tailored resume reorders, cuts and rewords,
and never adds a fact. The model is told so too, but a model can be wrong, or be led by a
posting, so nothing it writes is shown as a person's until this has read it. It knows a
line, the lines of their resume it says it rests on and whether that resume is in English,
and nothing else: not the posting, not their profile, not the rest of the resume.

It refuses a line that holds, and its source does not, a number, amount or date; a name; a
word of a title, a rank or a degree; or a no. It refuses one whose number means another thing
than in the source: two things counted change numbers, "by 5%" becomes "to 5%", or "3 of 12"
becomes 12. It refuses one that leaves out a word by which the source says less, or moves it
to another thing: a no, the "assistant" of a title, or the "helped" or "learning" before a
claim. Last, it refuses one with no number and no telling word in common with its source.

What it cannot read it does not trust. A line of a resume that is not in English may use only
the words of its source. A line stands only as a whole copy when it or its source has a link,
an address or a telephone number, and one with a handle, such as "@tidetools", needs the same
handle in its source.

When in doubt it refuses, and the person's own words are shown instead, but for what is let by
on purpose: a "supported" said of something else and help told as support, both told of in
``held_back.py``, and, below, what a source says in words that are unknown here.

**What it cannot catch.** It compares words and does not understand them. So it lets through:

- a claim made in ordinary words, such as "designed" for "worked on", or a meaning made stronger;
- a claim made outright that the source holds back, when the line says "supported" of something
  else;
- "served 70 customers" or "support for customers" where the source says "helped";
- a degree, a title, an employer or a skill that the source names in words unknown here as one not
  held, somebody else's or only hoped for: "60 credits toward", "worked for the director" or
  "applied to". More words on the lists would refuse honest lines too, which was judged worse;
- a name or a title written in small letters that no list here has, such as "team leader";
- two true facts of the source joined into a false one, as when the "fluent" of one language is
  given to another, or its number given to something it does not count;
- a claim whose "helped" or "not" is in the half of its sentence on another line of the resume,
  which the model did not name;
- and what else a line leaves out.

Only the person can tell those, so the page asks them to read each line against their own.
``tests/invented_rewordings.txt`` holds examples of them all, as its limits.
"""

import re
from typing import Literal

from job_board.tailoring.held_back import says_a_no, says_a_no_otherwise, says_outright
from job_board.tailoring.languages import english_over_others
from job_board.tailoring.quantities import (
    Quantity,
    changes_by_or_to,
    counted,
    quantities,
    wholes,
)
from job_board.tailoring.ranks import lowered_titles, raises_a_title, titles_of
from job_board.tailoring.word_forms import (
    WORD,
    is_latin,
    shares,
    stems_of,
    without_possession,
    words_of,
    written_out,
)
from job_board.tailoring.word_lists import (
    ENDINGS_OF_A_NAME,
    NAMES_WRITTEN_SMALL,
    ORDINARY_WORDS_TOO,
    TITLE_WORDS,
    may_open_a_line,
    may_open_a_part,
)
from job_board.text.plain_words import holds, on_one_line, plain, unbroken

type Added = Literal["contact", "number", "unread", "title", "name", "negation", "claim", "nothing"]

_ADDRESS = re.compile(
    r"\S@\S|https?:|\bwww\.|\b[\w-]+\.(?:com|org|net|io|dev|me|co|edu|gov|app|ai|info|uk|ca|de|fr)/\S"
)
_HANDLE = re.compile(r"(?<!\w)@(?=[\w.-]*[^\W\d_]{2})[\w.-]*\w")  # someone's name on a service
_TELEPHONE = re.compile(r"(?<![\w.])\+?\(?\d(?:[ ().-]{0,3}\d){6,14}(?!\w)")
_THOUSANDS = re.compile(r"\d{1,3}(?: \d{3})+")
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_OPENS_A_SENTENCE = re.compile(r"(?:^|[.!?\u3002\uff01\uff1f])[^\w.]*$")
_OPENS_A_PART = re.compile(r"[:;|][^\w.]*$")  # as each of "Tools: Go; Python | Django" does
_JOINED_NAMES = re.compile("-(?:and|or|to)-")  # "Oracle-to-PostgreSQL" is two names
_HAS_A_SIGN = re.compile(r"[^\W_][&+#.@_]|[+#]")


def added_fact(line: str, source: Source, *, in_english: bool) -> Added | None:
    """What kind of thing the line says that its source does not, or None when it may stand.

    ``in_english`` is what ``languages.is_in_english`` says of the whole resume it is from.
    """
    own = source.own
    if _is_a_copy(line, own):
        return None
    if _holds_contact_details(line) or _holds_contact_details(own):
        return "contact"
    if not _handles(line) <= _handles(own):
        return "contact"
    said, rest = quantities(line)
    if (
        not said <= source.may_be_said
        or source.counts_otherwise(line)
        or source.measures_otherwise(line, said)
    ):
        return "number"
    rest = written_out(rest)
    named = words_of(rest)
    words = [word.casefold() for word in named]
    if any(not is_latin(word) and not source.holds(word) for word in words):
        return "unread"
    if any(word in TITLE_WORDS and word not in source.titles for word in titles_of(words)):
        return "title"
    if raises_a_title(_as_written(line), source.lowered_titles):
        return "title"
    if any(not _may_be_named(word, at, source) for word, at in _words_in_place(rest)):
        return "name"
    asked = plain(_with_dashes(written_out(line)))
    if says_a_no_otherwise(asked, source.plain):
        return "negation"
    if says_outright(asked, source.plain):
        return "claim"
    can_be_read = in_english and not _is_in_another_language(named, source)
    if not can_be_read and any(not source.holds(word) for word in words):
        return "unread"
    if not said and not any(source.shares(word) for word in words):
        return "nothing"
    return None


class Source:
    """The person's own lines that a line rests on, as ``own_lines.text_of`` gives them."""

    def __init__(self, own: str) -> None:
        self.own = own
        readings = unbroken(plain(written_out(own), keep_case=True))
        self.with_capitals = [on_one_line(reading) for reading in readings]
        self._folded = [reading.casefold() for reading in self.with_capitals]
        # One reading, since a no or a "helped" is read in its sentence: with a word that a line
        # broke at a hyphen left in its halves.
        self.plain = _as_written(own)
        self.words = [word for reading in self.with_capitals for word in words_of(reading)]
        words = [word.casefold() for word in self.words]
        self.titles = set(titles_of(words))
        self.lowered_titles = lowered_titles(self.plain)
        self._stems = stems_of(words)
        # By an empty line, so that no number of one counts the words of the next.
        readings_apart = "\n\n".join(unbroken(own))
        self._counted = counted(readings_apart)
        self._wholes = wholes(readings_apart)
        self._changes = changes_by_or_to(readings_apart)
        said = {quantity for reading in unbroken(own) for quantity in quantities(reading)[0]}
        if says_a_no(self.plain):
            said.add(Quantity("0"))  # "no downtime" is "zero downtime"
        self.may_be_said = {weaker for quantity in said for weaker in quantity.and_weaker()}

    def counts_otherwise(self, line: str) -> bool:
        """Whether the line gives a thing the number that the text gives to another.

        The 3 in a line's "3 of 12 bids" is not read as a number of bids: the text may have it
        apart, as in "bid 12 times and won 3".
        """
        return any(
            word in self._counted and not numbers <= self._counted[word]
            for word, numbers in counted(line, parts=False).items()
        )

    def measures_otherwise(self, line: str, said: set[Quantity]) -> bool:
        """Whether a number of the line means another thing than it does in the text.

        It is then what the text's own number is out of, said without that one, or a change
        "to" a percentage, an amount or a time that was one "by" it, or the other way about.
        """
        numbers = {number for quantity in said for number in (quantity.first, quantity.last)}
        return any(
            whole in numbers and numbers.isdisjoint(parts) for whole, parts in self._wholes.items()
        ) or any(
            quantity in self._changes and not words <= self._changes[quantity]
            for quantity, words in changes_by_or_to(line).items()
        )

    def holds(self, word: str) -> bool:
        return any(holds(reading, word) for reading in self._folded)

    def shares(self, word: str) -> bool:
        return any(shares(word, self._stems, reading) for reading in self._folded)

    def names(self, word: str) -> bool:
        """Whether the text has the word, as one or as several, for what the line says with it.

        A word that is a plain one too is a name only with a capital, so a line that gives it one
        needs it so in the text: neither "a window" nor "windows" is Windows.
        """
        forms = (word, word.removesuffix("s"), f"{word}s")
        if word == word.casefold() or ORDINARY_WORDS_TOO.isdisjoint(map(str.casefold, forms)):
            return any(self.holds(form.casefold()) for form in forms)
        spellings = [spelling for form in forms for spelling in (form.capitalize(), form.upper())]
        return any(holds(text, spelling) for text in self.with_capitals for spelling in spellings)


def _as_written(text: str) -> str:
    """The text as plain text that keeps its numbers and capitals."""
    return plain(_with_dashes(written_out(text)), keep_case=True)


def _with_dashes(text: str) -> str:
    """The text with a long dash as a short one between spaces, since it parts two things."""
    return re.sub("[\u2014\u2015]", " - ", text)


def _is_a_copy(line: str, own: str) -> bool:
    """Whether the line is one of the lines it rests on, or all of them, however laid out."""
    copied = on_one_line(plain(line))
    whole = [on_one_line(plain(text)) for text in (own, *own.splitlines())]
    return copied != "" and copied in whole


def _holds_contact_details(text: str) -> bool:
    text = plain(text)
    if _ADDRESS.search(text):
        return True
    return any(
        not _THOUSANDS.fullmatch(number) and not _YEAR.search(number)
        for number in _TELEPHONE.findall(text)
    )


def _handles(text: str) -> set[str]:
    return set(_HANDLE.findall(plain(text)))


def _words_in_place(text: str) -> list[tuple[str, str]]:
    """Each word, and all that stands before it in the text."""
    return [(without_possession(found[0]), text[: found.start()]) for found in WORD.finditer(text)]


def _may_be_named(word: str, before: str, source: Source) -> bool:
    """Whether the word is no name, or one the source has."""
    small = word.casefold()
    has_a_capital = word != small
    if word == "I" or not (has_a_capital or small in NAMES_WRITTEN_SMALL or _HAS_A_SIGN.search(word)
                           or any(map(str.isdigit, word))):  # fmt: skip
        return True
    if source.names(word):
        return True
    first, _, rest = word.partition("-")
    # Only the first letter may be a capital for where the word stands: "GO" is still a name.
    if word[1:] == small[1:] and any(_opens(part, before) for part in (small, first.casefold())):
        return True
    if rest in ENDINGS_OF_A_NAME:
        return _may_be_named(first, before, source)
    joined = _JOINED_NAMES.split(word)
    return len(joined) > 1 and all(_may_be_named(name, before, source) for name in joined)


def _opens(word: str, before: str) -> bool:
    """Whether a capital is the word's for where it stands, and does not make it a name.

    A verb as it stands may be the name of a tool, and between the marks of a list it is read
    as one: "Go; Drive; Launch".
    """
    if _OPENS_A_SENTENCE.search(before):
        return may_open_a_line(word)
    return _OPENS_A_PART.search(before) is not None and may_open_a_part(word)


def _is_in_another_language(words: list[str], source: Source) -> bool:
    """Whether the line is not in English, by its small words, or by its source's where its own
    tell neither way. Where neither tells, it is held to the rules for English.
    """
    return (english_over_others(words) or english_over_others(source.words)) < 0
