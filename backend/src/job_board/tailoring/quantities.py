"""The numbers, amounts and dates a text says, each read as one thing however it is written.

"Eight" is 8, "$1.2 million" is $1.2M, "Mar 2019" is 03/2019 and "twice" is 2x. A number is
read with all that makes it say what it says: its unit, "over" or "up to" before it, and the
other end of its range. So 35 is not 35%, and 2019 is not 2019 to 2021.

What is not understood is read as something of its own, which only the same words equal.
"""

import re
import unicodedata
from collections.abc import Iterator
from decimal import Decimal
from typing import NamedTuple

from job_board.tailoring.word_lists import SAID_ANYWHERE, separate
from job_board.tailoring.wording import stem, stretches
from job_board.text.plain_words import plain

NOW = "now"


class Quantity(NamedTuple):
    """One of them. ``first`` is a word where there is no number: "weekly", "hundreds"."""

    first: str
    last: str = ""  # the other end of a range, or ``NOW``
    unit: str = ""
    last_unit: str = ""
    bound: str = ""

    def and_weaker(self) -> Iterator[Quantity]:
        """This one, and what a line may make of it by leaving out a part that only adds to it.

        A month goes from beside its year, and "over", "at least", "early", "mid" and "late"
        go from beside a number: what is left was said too. "Up to", "about" and "nearly"
        stay, since without them the line says more.
        """
        for bound in (self.bound, *_WEAKER_BOUNDS.get(self.bound, ())):
            for first in _less_exact(self.first):
                for last in _less_exact(self.last):
                    yield self._replace(first=first, last=last, bound=bound)


_WEAKER_BOUNDS = {
    "over": ("at least", ""),
    "at least": ("",),
    "early": ("",),
    "mid": ("",),
    "late": ("",),
}


def _less_exact(value: str) -> list[str]:
    """A date, then the month and the year of it. Any other number alone."""
    date = _DATE.fullmatch(value)
    return [value] if date is None else list(dict.fromkeys([value, value[:7], value[:4]]))


_ONES = {
    word: number
    for number, word in enumerate(
        separate(
            "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen"
            " fifteen sixteen seventeen eighteen nineteen"
        )
    )
} | {"single": 1}
_TENS = {
    word: 10 * number
    for number, word in enumerate(
        separate("twenty thirty forty fifty sixty seventy eighty ninety"), start=2
    )
}
_ORDINALS = {
    word: number
    for number, word in enumerate(
        separate("first second third fourth fifth sixth seventh eighth ninth tenth"), start=1
    )
}
_TIMES = {
    **dict.fromkeys(("double", "doubled", "doubles", "doubling", "twice"), 2),
    **dict.fromkeys(("triple", "tripled", "triples", "tripling", "thrice"), 3),
    **dict.fromkeys(("quadruple", "quadrupled", "quadruples", "quadrupling"), 4),
}
_MAGNITUDES = {
    "dozen": 12,
    "k": 1_000,
    "thousand": 1_000,
    **dict.fromkeys(("m", "mm", "mn", "million"), 1_000_000),
    **dict.fromkeys(("b", "bn", "billion"), 1_000_000_000),
    **dict.fromkeys(("t", "tn", "trillion"), 1_000_000_000_000),
}
_MONTHS = {
    spelling: number
    for number, spellings in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sept", "sep"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ),
        start=1,
    )
    for spelling in spellings
}
_SPELLINGS_OF_UNITS = {
    "%": ("%", "percent", "per cent", "pct"),
    "percentage point": ("percentage point", "percentage points"),
    "$": ("dollar", "dollars"),
    "\u20ac": ("euro", "euros"),
    "\u00a3": ("pound", "pounds"),
    "x": ("x", "times"),
    "th": ("st", "nd", "rd", "th"),
    "millisecond": ("ms", "millisecond", "milliseconds"),
    "second": ("s", "sec", "secs", "second", "seconds"),
    "minute": ("min", "mins", "minute", "minutes"),
    "hour": ("h", "hr", "hrs", "hour", "hours"),
    "night": ("night", "nights"),
    "day": ("day", "days"),
    "week": ("wk", "wks", "week", "weeks"),
    "month": ("mo", "mos", "month", "months"),
    "quarter": ("quarter", "quarters"),
    "year": ("yr", "yrs", "year", "years"),
    "decade": ("decade", "decades"),
    "kb": ("kb", "kilobyte", "kilobytes"),
    "mb": ("mb", "megabyte", "megabytes"),
    "gb": ("gb", "gigabyte", "gigabytes"),
    "tb": ("tb", "terabyte", "terabytes"),
    "pb": ("pb", "petabyte", "petabytes"),
    **{code: (code,) for code in separate("usd eur gbp cad aud chf jpy inr sgd")},
}
_UNITS = {
    spelling: unit for unit, spellings in _SPELLINGS_OF_UNITS.items() for spelling in spellings
}
# Words for a stretch of time or for now, and counts without a number. Each says how often,
# how long, when or how many, so it is held to the source like a number.
_SAID_WITHOUT_A_NUMBER = {
    **{
        spelling: unit
        for unit in separate("second minute hour night day week month quarter year decade")
        for spelling in _SPELLINGS_OF_UNITS[unit]
        if len(spelling) > 3
    },
    "day": "day",
    "hourly": "hour",
    "nightly": "night",
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
    "quarterly": "quarter",
    **dict.fromkeys(("yearly", "annual", "annually"), "year"),
    **dict.fromkeys(("now", "current", "currently", "today", "present", "ongoing"), NOW),
    **dict.fromkeys(("autumn", "fall"), "autumn"),
    **{
        word: word
        for word in separate(
            "winter spring summer dozens hundreds thousands millions billions countless"
            " several many multiple numerous"
        )
    },
}
_BOUNDS = {
    "over": "over|more than|above|exceed(?:s|ed|ing)|surpass(?:es|ed|ing)|greater than|beyond"
    "|in excess of|upwards? of",
    "at least": "at least|a minimum of|no (?:less|fewer) than",
    "under": "under|below|less than|fewer than",
    "up to": "up to|at most|as (?:many|much) as|a maximum of|no more than",
    "about": "about|around|roughly|approximately|approx\\.?|circa|an estimated|estimated|some|~",
    "nearly": "nearly|almost|close to|approaching",
    "early": "early",
    "mid": "mid|middle of",
    "late": "late",
    "top": "top",
    "average": "(?:an )?average of|averag(?:e|es|ed|ing)",
    "every": "every|each",
    "last": "last|past",
    "next": "next",
}

_DATE = re.compile(r"\d{4}m\d\d(?:d\d\d)?")  # how a month of a year, or a day of one, is kept
_YEAR = r"(?:19|20)\d\d"
_A_YEAR = re.compile(rf"{_DATE.pattern}|{_YEAR}")
_MONEY = "$\u00a2-\u00a5\u20a0-\u20bf"


def _any_of(words: object) -> str:
    """A pattern for any of the words, the longest first, so that none hides another."""
    assert isinstance(words, dict)
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


_SMALL = rf"(?:(?:{_any_of(_TENS)})(?:[- ](?:{_any_of(_ONES)}))?|{_any_of(_ONES)})"
_IN_WORDS = re.compile(
    rf"\b(?:(?:{_SMALL}|a)[- ])?hundred(?:(?: and)?[- ]{_SMALL})?\b|\b{_SMALL}(?=(?:[- ]?fold)?\b)",
    re.I,
)
_ORDINAL = re.compile(rf"(?<!per )(?<!each )(?<!every )(?<!/)\b(?:{_any_of(_ORDINALS)})\b", re.I)
_GROUPED = re.compile(r"(?<![\w.,/-])\d{1,3}(?:[ ']\d{3})+(?!\w|[.,]\d)")  # 1 200 000
_BULLET = re.compile(r"\n\s*-\s+")  # which makes no range of "a team of 5" and "- 3 services"
# "Requests a second" is a rate, and "a second team" is a number.
_A_SECOND = re.compile(
    r"\ba second(?=\s*(?:$|[^\w\s]|(?:and|at|by|for|from|in|on|to|while|with)\b))", re.I
)
_MULTIPLE = re.compile(rf"\b(?:{_any_of(_TIMES)})\b", re.I)
_FOLD = re.compile(r"(?<=\d)[- ]?fold\b", re.I)
_HALF = re.compile(r"\b(?:half|halved|halves|halving)\b(?:(?= an? )(?: an?))?", re.I)
_A_HALF = "0.5"
_ONE_OF_A_SIZE = re.compile(r"\ban? (?=(?:dozen|thousand|million|billion|trillion)\b)", re.I)
_LARGE = re.compile(
    r"(?<![\w.,])(\d(?:[\d,.]*\d)?)(?:(k|K|M|MM|mn|B|bn|T|tn)(?![A-Za-z])"
    r"|[- ]?(?:(?i:(dozen|thousand|million|billion|trillion))\b))"
)
_LARGE_MONEY = re.compile(rf"([{_MONEY}] ?)(\d(?:[\d,.]*\d)?)()(m|mm|b)(?![A-Za-z])")
_MONTH = rf"(?:{_any_of(_MONTHS)})\b\.?"
_MONTHS_OF_ONE_YEAR = re.compile(rf"\b({_MONTH})\s*(-|to|through)\s*({_MONTH})\s+({_YEAR})\b", re.I)
_MONTH_FIRST = re.compile(
    rf"\b({_MONTH})(?:\s+(\d\d?)(?:st|nd|rd|th)?)?,?\s+(?:of\s+)?({_YEAR})\b", re.I
)
_DAY_FIRST = re.compile(rf"\b(\d\d?)(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH}),?\s+({_YEAR})\b", re.I)
_MONTH_IN_DIGITS = re.compile(rf"(?<![\w/.])(0?[1-9]|1[0-2])[/.]({_YEAR})(?![\w/])")
_YEAR_THEN_MONTH = re.compile(rf"(?<![\w-])({_YEAR})-(0[1-9]|1[0-2])(?![\w-])")

_ONE = re.compile(
    rf"""
    (?P<sign> [A-Z]{{0,3}}[{_MONEY}]\s? | (?:USD|EUR|GBP|CAD|AUD|CHF|JPY|INR|SGD)\s )?
    (?<![A-Za-z0-9_.])
    (?P<value> {_DATE.pattern} | \d+(?:[./:]\d+){{2,}} | \d+[/:]\d+
             | \d{{1,3}}(?:,\d{{2,3}})*,\d{{3}}(?:\.\d+)?(?![\d,]) | \d+(?:\.\d+)? )
    (?P<and_more> \+ )?
    (?: [ -]?(?P<unit> (?i:{_any_of(_UNITS)}) )(?![A-Za-z]) | (?P<unknown_unit> [A-Za-z]+ ) )?
    (?P<or_more> \+ | \ (?:or|and)\ (?:more|over|above|up)\b )?
    """,
    re.X,
)
_BOUND = re.compile(
    "|".join(rf"(?P<b{place}>(?:{words}))" for place, words in enumerate(_BOUNDS.values())), re.I
)
_BOUND_BEFORE = re.compile(rf"(?<!\w)(?:{_BOUND.pattern})[ -]?(?:the )?$", re.I)
_MINUS_BEFORE = re.compile(r"(?<=[ (])-$")
_TO = (
    re.compile(  # with the word for a year between them, and "to", in Chinese, Japanese and Korean
        r"\s*[\u5e74\ub144]?\s*(?:[-~]|to|through|thru|until|till|\u81f3|\u5230|\u304b\u3089)\s*",
        re.I,
    )
)
_UNTIL_NOW = re.compile(
    r"\s*(?:-|to|through|until|till)\s*(?:present|now|current|today|date)\b", re.I
)
_SINCE_BEFORE = re.compile(r"\bsince $", re.I)
_BETWEEN_BEFORE = re.compile(r"\bbetween $", re.I)
_WORD_FOR_TIME = re.compile(
    r"\b(?:(in|within|over|for|after|under|than|about|around|nearly|almost|just|to) (?:an?|the) )?"
    rf"({_any_of(_SAID_WITHOUT_A_NUMBER)})\b",
    re.I,
)

# What stands between a length of time and what filled it: "two years' experience with Java".
_OF_THAT_TIME = re.compile(r"'?(?: (?:experience|in|of|with)\b)*")
_NEXT_WORD = re.compile(r"[ -]([A-Za-z][\w']*)")
_WHOSE = "the|my|our|your|his|her|its|their"
_OUT_OF = re.compile(rf" \(?(?:out )?of (?:(?:{_WHOSE}|these|those|a total of|a possible) )?", re.I)
# These read a part of a whole too, but may find two numbers that have nothing to do with each
# other: "trained 5 in 12 schools", "Java 8 / 11". So the first has to be the smaller, what is
# after a slash has to be what a grade is out of, and neither form gives a line leave to count
# anything by the first.
_IN = re.compile(rf" in (?:(?:{_WHOSE}) )?", re.I)
_SLASH = re.compile(r" ?/ ?")
_BEST_GRADES = {4, 5, 10, 20, 100}
_ON_A = re.compile(r" \(?(?:on (?:an? |the ))?", re.I)
_SCALE = re.compile(r"[ -](?:[a-z]+[ -])?scale\b", re.I)
_BY_OR_TO = re.compile(r"\b(by|to) $", re.I)
# These only stress the number, on either side of a bound: "to just 5%", "to about a 5% level".
_STRESSED = re.compile(r"(?<= )(?:(?:just|only|an?|the|down) )+$", re.I)
# Characters, which hold "by" or "to" with a bound and a few such words after it: all that
# stands before a number, read again for each one, would take the square of the line's length.
_LONGEST_BEFORE = 60
_WORDS_COUNTED = 3  # "two junior backend engineers": further on, a word is of something else


def quantities(text: str) -> tuple[set[Quantity], str]:
    """What the text says in numbers, and the rest of it, as plain text with its capitals."""
    text = _in_digits(text)
    said: set[Quantity] = set()
    rest = ""
    seen_to = 0
    ones = list(_ONE.finditer(text))
    while ones:
        first = ones.pop(0)
        before = text[seen_to : first.start()]
        rest += _without_bound(before) + " "
        seen_to = first.end()
        last = NOW if _SINCE_BEFORE.search(before) else ""
        last_unit = ""
        if until_now := _UNTIL_NOW.match(text, seen_to):
            last, seen_to = NOW, until_now.end()
        elif ones and _joined(before, text[seen_to : ones[0].start()]):
            second = ones.pop(0)
            last, last_unit, seen_to = _value(second), _unit(second), second.end()
        unit = _unit(first) or last_unit  # "5 to 10 days" is "5 days to 10 days"
        last_unit = last_unit or (unit if last not in ("", NOW) else "")
        said.add(Quantity(_value(first), last, unit, last_unit, _bound(before, first)))
    rest += text[seen_to:]
    said.update(
        Quantity("1", unit=word) if as_a_length and word in _UNITS else Quantity(word)
        for as_a_length, spelling in _WORD_FOR_TIME.findall(rest)
        for word in (_SAID_WITHOUT_A_NUMBER[spelling.casefold()],)
    )
    return said, rest


def counted(text: str, *, parts: bool = True) -> dict[str, set[str]]:
    """Each thing the text counts, by the stem of its word, and every number it is given.

    In "8 senior engineers and 3 designers" the words straight after a number are counted by
    it, up to a small word or a mark. A year counts nothing, whatever stands after it. In "3 of
    12 bids" there are 3 bids too, unless parts are not asked for.
    """
    numbers: dict[str, set[str]] = {}
    for stretch in stretches(text):
        stretch = _in_digits(stretch)
        for one, part in _with_parts(stretch):
            if _A_YEAR.fullmatch(one["value"]):
                continue
            at = one.end()
            if one["unit"] and (of_that_time := _OF_THAT_TIME.match(stretch, at)):
                at = of_that_time.end()
            for _ in range(_WORDS_COUNTED):
                word = _NEXT_WORD.match(stretch, at)
                if word is None or word[1].casefold() in SAID_ANYWHERE:
                    break
                given = numbers.setdefault(stem(word[1].casefold()), set())
                given.add(_value(one))
                if parts and part:
                    given.add(part)
                at = word.end()
    return numbers


def wholes(text: str) -> dict[str, set[str]]:
    """Each number the text gives only as what others are out of, with those others.

    So 4.0 with 3.2 in "a grade of 3.2 of 4.0", which is no grade of 4.0.
    """
    parts: dict[str, set[str]] = {}
    alone: set[str] = set()
    for stretch in stretches(text):
        for one, part in _with_parts(_in_digits(stretch), likely_too=True):
            if part:
                parts.setdefault(_value(one), set()).add(part)
            else:
                alone.add(_value(one))
    return {whole: found for whole, found in parts.items() if whole not in alone}


def _with_parts(stretch: str, *, likely_too: bool = False) -> Iterator[tuple[re.Match[str], str]]:
    """Each number of the stretch, and the one before it where that is a part out of it, or "".

    ``likely_too`` reads as parts those that ``_is_likely_whole`` tells, which only keeps lines out.
    """
    before: re.Match[str] | None = None
    for one in _ONE.finditer(stretch):
        is_whole = (
            before is not None
            and not _unit(before)
            and not _A_YEAR.fullmatch(one["value"])  # "third of 2019"
            and (
                _OUT_OF.fullmatch(stretch, before.end(), one.start()) is not None
                or (likely_too and _is_likely_whole(stretch, before, one))
            )
        )
        yield one, _value(before) if before is not None and is_whole else ""
        before = one


def _is_likely_whole(stretch: str, part: re.Match[str], whole: re.Match[str]) -> bool:
    """Whether they are "3 in 12", "3.2 / 4.0" or "3.2 on a 4.0 scale"."""
    try:
        least, most = Decimal(_value(part)), Decimal(_value(whole))
    except ArithmeticError:  # a date, or "3/4"
        return False
    between = part.end(), whole.start()
    if least >= most:
        return False
    if _SCALE.match(stretch, whole.end()) and _ON_A.fullmatch(stretch, *between):
        return True
    if _SLASH.fullmatch(stretch, *between):
        return most in _BEST_GRADES
    return not _unit(whole) and _IN.fullmatch(stretch, *between) is not None  # "3 in 12 months"


def changes_by_or_to(text: str) -> dict[tuple[str, str], set[str]]:
    """Each number with a unit that stands after "by" or "to", and after which of the two.

    "Cut by 5%" and "cut to 5%" are two results, and so are "by half" and "to half". A number of
    things is not looked at, since both may be said of it: "used by 3 teams", "given to 3 teams".
    Nor is one that says which: "by third parties".
    """
    found: dict[tuple[str, str], set[str]] = {}
    for stretch in map(_in_digits, stretches(text)):
        for one in _ONE.finditer(stretch):
            value, unit = _value(one), _unit(one)
            if unit == "th" or not (unit or value == _A_HALF):
                continue
            just_before = stretch[max(0, one.start() - _LONGEST_BEFORE) : one.start()]
            just_before = _without_bound(_STRESSED.sub("", just_before))
            if word := _BY_OR_TO.search(_STRESSED.sub("", just_before)):
                found.setdefault((value, unit), set()).add(word[1].casefold())
    return found


def _joined(before: str, between: str) -> bool:
    """Whether two numbers with this between them are the ends of one range."""
    if _TO.fullmatch(between):
        return True
    return between.strip() == "and" and _BETWEEN_BEFORE.search(before) is not None


def _value(one: re.Match[str]) -> str:
    return one["value"].replace(",", "")


def _unit(one: re.Match[str]) -> str:
    unit = one["unit"] or one["unknown_unit"] or one["sign"] or ""
    return _UNITS.get(unit.strip().casefold(), unit.strip().casefold())


def _bound(before: str, one: re.Match[str]) -> str:
    if one["and_more"] or one["or_more"]:
        return "at least"
    if _MINUS_BEFORE.search(before):
        return "minus"
    found = _BOUND_BEFORE.search(before)
    if found is None:
        return ""
    return next(bound for place, bound in enumerate(_BOUNDS) if found[f"b{place}"])


def _without_bound(before: str) -> str:
    return _BOUND_BEFORE.sub("", before)


def _in_digits(text: str) -> str:
    """Plain text in which every number and date that is understood is written in digits."""
    # The i without a dot is no "i" to the tables of words here, and is one to their patterns.
    text = text.replace("\u0131", "i")
    # A long dash parts two words, and is a space in plain text, but between dates it is "to".
    text = re.sub("[\u2014\u2015]", "-", "".join(map(_ascii_digit, text)))
    text = plain(_BULLET.sub("; ", text), keep_case=True)
    text = " ".join(text.split())
    text = _GROUPED.sub(lambda number: re.sub("[ ']", "", number[0]), text)
    text = _IN_WORDS.sub(lambda words: str(_of_words(words[0])), text)
    text = _A_SECOND.sub("per second", text)
    text = _ORDINAL.sub(lambda word: f"{_ORDINALS[word[0].casefold()]}th", text)
    text = _MULTIPLE.sub(lambda word: f"{_TIMES[word[0].casefold()]}x", text)
    text = _HALF.sub(_A_HALF, _FOLD.sub("x", text))
    text = _ONE_OF_A_SIZE.sub("1 ", text)
    text = _LARGE_MONEY.sub(lambda found: found[1] + _times(found[2], found[4]), text)
    text = _LARGE.sub(lambda found: _times(found[1], found[2] or found[3]), text)
    text = _MONTHS_OF_ONE_YEAR.sub(
        lambda found: f"{_date(found[4], found[1])} to {_date(found[4], found[3])}", text
    )
    text = _DAY_FIRST.sub(lambda found: _date(found[3], found[2], found[1]), text)
    text = _MONTH_FIRST.sub(lambda found: _date(found[3], found[1], found[2]), text)
    text = _MONTH_IN_DIGITS.sub(lambda found: f"{found[2]}m{int(found[1]):02}", text)
    return _YEAR_THEN_MONTH.sub(_month_unless_a_range, text)


def _ascii_digit(character: str) -> str:
    """The digits of any script as 0 to 9, and a half or a square as a number of its own."""
    if character.isdecimal():
        return str(unicodedata.decimal(character))
    if unicodedata.category(character) == "No":
        return f" {unicodedata.numeric(character):g}"
    return character


def _of_words(words: str) -> int:
    total = 0
    for word in re.findall("[a-z]+", words.casefold()):
        if word == "hundred":
            total = max(total, 1) * 100
        else:
            total += _ONES.get(word, 0) + _TENS.get(word, 0)
    return total


def _times(number: str, magnitude: str) -> str:
    try:
        value = Decimal(number.replace(",", "")) * _MAGNITUDES[magnitude.casefold()]
    except ArithmeticError:  # "1.2.3 million"
        return f"{number}{magnitude}"
    return f"{value.normalize():f}"


def _date(year: str, month: str, day: str | None = None) -> str:
    in_year = f"{year}m{_MONTHS[month.rstrip('.').casefold()]:02}"
    return f"{in_year}d{int(day):02}" if day else in_year


def _month_unless_a_range(found: re.Match[str]) -> str:
    """2019-03 is a month, and 2010-11 may be two years, so it is left as it is."""
    year, month = found[1], found[2]
    return f"{year}m{month}" if int(month) <= int(year[2:]) else found[0]
