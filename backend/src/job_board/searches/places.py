"""Whether a posting's place is one a person would work in.

Invariant: a posting is left out only when every place it names is read, and
none of them suits. No place, and a place this code cannot read, are kept for
the scorer to judge: a posting kept wrongly costs one rating, one left out
wrongly is a lead never seen.

A place reads as a list of offers, and one that suits is enough: "New York, NY
or Remote" is an office and a remote role. A name with two meanings suits by
either, so "Remote - CA" is California and Canada. A country or a state with no
city may be an office anywhere in it or a remote role for people there, and
suits as either; with "remote" beside it, it is only the second, unless it is
one of a list ("SF, NY, Remote"). "Remote" beside a city is also a remote role
open to that city's whole country, since boards write the team's city there as
often as a limit. A posting its source marks as remote has "remote" beside every
place it names; any other mark adds nothing.

A listed city just before a state or a country that none of its area lies in is
another town of that name: "Newark" is beside New York, "Newark, DE" is a town
in Delaware. Where a list is as likely the two stay a list, so "SF, NY, Remote"
and "London, US-Remote" lose neither place. A city abroad beside its own region's
code is either: "Perth, WA" is in Western Australia or in Washington State.

``near_an_office`` and ``would_move_for`` answer a narrower question for the rank
of a lead: which places are in or around a city the person named, and which
companies they would move for. They use the same reading, and give nothing the
benefit of the doubt: a place that cannot be read is not near. ``found_for`` is
the same reading again, for a place typed to look through the leads with.

What this misses:

- A city in the same metropolitan area as the person's is kept however far
  across it they live, and so is a smaller town that ``place_names`` does not
  list in any state the area lies in. Days in the office are the scorer's to
  weigh.
- A city the person typed that ``place_names`` does not know is compared by its
  name alone unless they typed its state or listed states they can work from.
- Abroad, a country's regions read as the country, and a town not listed there
  as anywhere in it. Beside a code that is a state's too, such a town may be in
  either: "Walldorf, DE" is kept for a person in Germany and one in Delaware.
- A limit in words ("Pacific time", "within 50 miles") is not read, nor is a
  limit given only in the posting's description. PT, MT and CT beside "remote"
  are a time zone as often as a place, so "Remote, CT" is Connecticut or anywhere
  in the United States.
- "US, CA" reads as California, never as the United States and Canada.
- "Boston, Texas" reads as a Boston in Texas, and "London, Ireland" as a London
  in Ireland, though either may be a list of two places.
- A state before the city, or one whose name is a city too, does not say which
  town it is: "DE - Newark" is Delaware and New York, and "Vancouver,
  Washington" is the Canadian city and the American capital.
- To the rank, a part of New York, Washington or Los Angeles the list lacks is
  elsewhere before the city's bare name: "Midtown, New York" reads as "Syracuse,
  New York" does, as a town in the state, and so does a word that is no town, as
  in "Engineering - New York". "Midtown, New York, NY" is the city.
- A source may name no company, and the board's name stands in, run together. A
  company they would move for is known by it only when typed whole: "Acme" is
  not found in "acmerobotics", since no break says where a name ends.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import chain

from job_board import company_names
from job_board.profile_sections import Places
from job_board.searches.place_names import (
    METRO_STATES,
    NAMES,
    ONTARIO_CA,
    REGION_CODES,
    US,
    Place,
    folded,
)

type Meanings = tuple[Place, ...]

# The rank reads every lead's place while a person waits for the page, in time
# that grows with the text, and a board may send one of any length. The names of all the
# US states on one line come to about 540 characters.
LONGEST_FOR_THE_RANK = 1_000


@dataclass(frozen=True)
class Offer:
    """One place a posting or a person names: every reading of it, and the names not read.

    ``sure`` are the same places without a reading that only a state's name gives:
    "Syracuse, New York" may be a part of the city, and most likely is not.

    ``alone`` are the cities it names with no state or country beside them, so
    that each may be another town of its name: "Newark", but not "Newark, NJ".
    """

    remote: bool
    places: tuple[Meanings, ...]
    sure: tuple[Meanings, ...]
    unread: frozenset[str]
    alone: frozenset[str]


# Between two places a person may choose from. A comma is not among them: it
# also joins a city to its state. "OR" in capitals after a comma is Oregon.
_CHOICE = re.compile(r"[;|/\\+&\n\r\u2022\u00b7]|\s(?:or|and)\s|(?<!,)\s(?:OR|AND|Or|And)\s")
# What says that the work is not remote. "Hybrid remote" is an office some days.
_NOT_REMOTE = re.compile(
    r"\b(?:not|non|no|hybrid)[ -]remote\b"
    # "Remote not available in Colorado" is remote everywhere else.
    r"|\bremote (?:is |work )?not (?:available|possible|allowed|offered)\b(?! (?:in|outside)\b)"
    r"|\bremote\s?[:-]\s?(?-i:[Nn]o)\b",  # in capitals it is Norway
    re.IGNORECASE,
)
_STEP = re.compile(r"[,:()\[\]{}\u2010-\u2015\-]")

# Words that say the work is remote.
_REMOTE = re.compile(
    r"\b(?:work(?:ing)?[ -]from[ -](?:home|anywhere)|wfh|remote(?:ly)?|anywhere|worldwide"
    r"|global(?:ly)?|distributed|virtual|telecommut(?:e|ing)|home[ -]based)\b",
    re.IGNORECASE,
)
# Time zones as American boards write them. Of these ``NAMES`` knows PT, MT and
# CT, as Portugal, Montana and Connecticut.
_CLOCKS = frozenset(
    {"pt", "mt", "ct", "et"} | {f"{zone}{half}t" for zone in "pmce" for half in "sd"}
)
# Words that name no place. Those of two letters only as written here: in
# capitals they are Indiana, Oregon and Norway.
_SMALL_WORDS = frozenset(
    {
        *("in", "or", "at", "on", "of", "to", "no", "and", "the"),
        *("In", "Or", "At", "On", "No"),
    }
)
_NOISE = frozenset(
    {
        *("only", "based", "within", "from", "the", "greater", "metro", "metropolitan", "area"),
        *("downtown", "office", "offices", "hq", "headquarters", "hub", "hybrid"),
        *("onsite", "on-site", "site", "in-office", "in-person", "person", "flexible", "first"),
        *("friendly", "eligible", "possible", "optional", "fully", "nationwide"),
        *("statewide", "various", "multiple", "several", "location", "locations", "cities"),
    }
)
# Names with such a word inside them, which is then no noise: "King of Prussia".
_NAMES_WITH_NOISE = [
    words
    for words in (name.split() for name in NAMES)
    if len(words) > 1 and not (_SMALL_WORDS | _NOISE).isdisjoint(words)
]
# No step names this many words of places. Its names are sought at every split
# of it, so a longer one, which a board may send, would take minutes to read.
_LONGEST_STEP = 12
# No town elsewhere has a name this short: "SF, TX" is a list of two places.
_LONGEST_SHORT_FORM = 3
# In a list it is the city as often as the state: "Boston, NY, SF".
_NEW_YORK = "ny"
# Read as a state, and all of it is one city: "Georgetown, DC" is in Washington.
_DISTRICT = "DC"
_COMPANY_ENDINGS = re.compile(company_names.ENDINGS)
# The endings take the square of a name's length, and a board may send one of any
# length. A company a person lists has at most 100 characters.
_LONGEST_COMPANY = 500
_HYPHENATED_NOISE = re.compile(r"\b(on|in)-(site|office|person)\b", re.IGNORECASE)


def _without_noise(step: str) -> str:
    words = step.split()
    plain = [folded(word) for word in words]
    named = {
        at
        for name in _NAMES_WITH_NOISE
        for start in range(len(words))
        if plain[start : start + len(name)] == name
        for at in range(start, start + len(name))
    }
    return " ".join(
        word
        for at, word in enumerate(words)
        if at in named
        or (
            word not in _SMALL_WORDS
            # "REMOTE IN US" is no remark about Indiana.
            and not (word == "IN" and at + 1 < len(words))
            and plain[at] not in _NOISE
            and not any(character.isdigit() for character in word)
        )
    )


def _names(step: str, *, typed: bool) -> list[str]:
    """One step of an offer as the names in it: "Austin TX" is a city and its state.

    A step of too many words is one name, which nothing knows, so it is not read.
    What a person ``typed`` may have its codes in small letters: "austin tx".
    """
    name = folded(step)
    if not name or name in NAMES:
        return [name] if name else []
    words = step.split()
    if len(words) > _LONGEST_STEP:
        return [name]
    for at in range(1, len(words)):
        head, tail = words[:at], words[at:]
        ends, rest = folded(" ".join(tail)), folded(" ".join(head))
        # A two-letter code only in capitals, so that no small word is one. Typed,
        # "me" is the one such word here that ends a place: "near me" is not Maine.
        if (
            len(ends) == 2
            and not tail[0].isupper()
            and not (typed and (ends != "me" or rest in NAMES))
        ):
            continue
        if any(place.city is None for place in NAMES.get(ends, ())) and (
            # "Fort Washington" is a town of its own, "Boston Massachusetts" is not.
            rest in NAMES or not _is_a_state_in_full(ends)
        ):
            return [*_names(" ".join(head), typed=typed), ends]
        if any(place == Place(US) for place in NAMES.get(rest, ())) and ends in NAMES:
            return [rest, ends]
    return [name]


def _is_a_state_in_full(name: str) -> bool:
    return len(name) > 2 and any(place.state and not place.city for place in NAMES[name])


def _holds(outer: Place, inner: Place) -> bool:
    """Whether ``inner`` is a narrower place inside ``outer``."""
    return (
        outer != inner
        and outer.city is None
        and outer.country == inner.country
        and outer.state in (None, inner.state)
    )


def _narrowed(meanings: Meanings, others: Meanings) -> Meanings:
    """What two names beside each other mean together: the narrower of each pair that fits.

    Nothing when they are two places in a list: no pair fits, or both may be
    cities, as in "New York, Buffalo", which is not Buffalo alone.
    """
    if any(place.city for place in meanings) and all(place.city for place in others):
        return ()
    fits = [
        second if _holds(first, second) else first
        for first in meanings
        for second in others
        if _holds(first, second) or _holds(second, first)
    ]
    return tuple(dict.fromkeys(fits or [place for place in meanings if place in others]))


def _town(name: str, region: Meanings) -> Meanings:
    """A town ``NAMES`` lacks, in the states its region means; a country stays a country."""
    return tuple(
        replace(place, city=name) if place.state and not place.city else place for place in region
    )


def _names_a_state(meanings: Meanings) -> bool:
    return any(place.state and not place.city for place in meanings)


def _doubted(region: Meanings) -> Meanings:
    """The cities a state's name also means, when a town ``NAMES`` lacks is just before it."""
    other_towns = tuple(place for place in region if place.state != _DISTRICT)
    return tuple(place for place in region if place.city) if _names_a_state(other_towns) else ()


def _is_a_city(name: str) -> bool:
    """Whether every meaning of a listed name is a city: "Newark" is, "New York" is a state too."""
    return all(place.city for place in NAMES[name])


def _is_one_region(name: str) -> bool:
    """Whether a listed name is one state or one country, or the code of one of each.

    Not the United States: a town there comes with its state, so "London, US" is
    a list, and so is a city beside a continent.
    """
    places = NAMES[name]
    return (
        all(place.city is None for place in places)
        and Place(US) not in places
        and sum(place.state is not None for place in places) <= 1
        and sum(place.state is None for place in places) <= 1
    )


def _is_another_town(city: str, region: str) -> bool:
    """Whether ``region``, named just after ``city``, has none of the areas ``NAMES`` knows it by.

    Then it is another town of that name: "Newark, DE" is not the Newark beside
    New York. What is as likely a list of two places stays a list.
    """
    return (
        len(city) > _LONGEST_SHORT_FORM
        and _is_one_region(region)
        and region != _NEW_YORK
        and not any(
            area.country == place.country and place.state in (None, *_states(area))
            for area in NAMES[city]
            for place in NAMES[region]
        )
    )


def _in_its_own_region(city: str, code: str) -> Meanings:
    """The meanings of ``city`` in a country where ``code`` is a region: "Perth" beside "WA"."""
    return tuple(place for place in NAMES[city] if code in REGION_CODES[place.country])


def _is_the_us(name: str) -> bool:
    return NAMES.get(name) == (Place(US),)


def _with_ontario(names: list[str]) -> list[str]:
    """The names with "Ontario, CA" as one, since it is two places.

    Not where they name a city too: "CA, Ontario, Toronto" is in the province.
    """
    if set(names[:2]) == set(ONTARIO_CA.split()) and all(map(_is_the_us, names[2:])):
        return [ONTARIO_CA, *names[2:]]
    return names


def _clocks_in(names: list[str]) -> frozenset[str]:
    """The names that are a time zone as likely as a place, of all those beside "remote".

    None when another place is among them: "Remote - NY, NJ, CT" lists states.
    """
    if all(name in _CLOCKS or _is_the_us(name) for name in names):
        return _CLOCKS.intersection(names) & NAMES.keys()
    return frozenset()


def _offer(text: str, *, typed: bool) -> Offer:
    parts = [
        _with_ontario(
            [
                name
                for step in _STEP.split(part)
                for name in _names(_without_noise(step), typed=typed)
            ]
        )
        for part in _REMOTE.split(_HYPHENATED_NOISE.sub(" ", _NOT_REMOTE.sub(",", text)))
    ]
    remote = len(parts) > 1
    if remote and list(chain(*parts)) == ["ok"]:
        parts = []  # "Remote OK" says remote is fine, not that it is in Oklahoma
    clocks = _clocks_in(list(chain(*parts))) if remote else frozenset()
    places: list[Meanings] = []
    unread: list[str] = []
    alone: dict[int, str | None] = {}  # the city each place is, while no state is beside it
    doubted: dict[int, Meanings] = {}  # what of each place only a state's name gives
    town: str | None = None  # the name just before, when it was not read
    in_the_us = False  # whether the country has been named
    for part in parts:
        # The city just before, while no state or country is beside it. One past
        # the word "remote" is not: "Boston, Remote - TX" is a list.
        city: str | None = None
        for name in part:
            if name in clocks:
                # Said beside the country, a time zone adds no second place to it.
                if not in_the_us:
                    places.append((*NAMES[name], Place(US)))
                continue
            in_the_us = in_the_us or _is_the_us(name)
            meanings = NAMES.get(name)
            if meanings is None:
                unread.append(name)
                town, city = name, None
                continue
            doubt: Meanings = ()
            if town is not None:
                doubt = _doubted(meanings)
                meanings = _town(town, meanings)
                town = None
            own = _in_its_own_region(city, name) if city is not None else ()
            if city is not None and (own or _is_another_town(city, name)):
                # "Lagos, LA" is Lagos, or a town in Louisiana, never Los Angeles.
                regions = tuple(place for place in meanings if place.city is None)
                unread.append(city)
                places[-1], city = (*own, *_town(city, regions)), None
            elif places and (both := _narrowed(places[-1], meanings)):
                places[-1], city = both, None
            else:
                places.append(meanings)
                city = name if _is_a_city(name) else None
            alone[len(places) - 1] = city
            # "Midtown, New York, NY" is the city. A country after it settles nothing.
            if doubt or _names_a_state(NAMES[name]):
                doubted[len(places) - 1] = doubt
    return Offer(
        remote,
        tuple(places),
        tuple(
            tuple(place for place in meanings if place not in doubted.get(at, ()))
            for at, meanings in enumerate(places)
        ),
        frozenset(unread),
        frozenset(name for name in alone.values() if name is not None),
    )


def offers(text: str, *, typed: bool = False) -> list[Offer]:
    """Every offer in a place's text; one that names nothing, such as "Hybrid", is left out.

    ``typed`` says that a person wrote it, and not a board.
    """
    read = [_offer(part, typed=typed) for part in _CHOICE.split(text)]
    return [offer for offer in read if offer.remote or offer.places or offer.unread]


@dataclass(frozen=True)
class _Office:
    """A city the person would go to: its meanings, and the names to look for as typed.

    ``alone`` are the names that may be it where no state or country is beside
    them: someone who typed "Newark, DE" is sent a "Newark" that says no more.
    """

    meanings: Meanings
    names: frozenset[str]
    alone: frozenset[str] = frozenset()


def _city(meanings: Meanings) -> Meanings:
    """What a name means where a city was asked for: "New York" is the city, not the state.

    "Ontario, CA" stays both the city and the province, which people type alike.
    """
    if meanings == NAMES[ONTARIO_CA]:
        return meanings
    return tuple(place for place in meanings if place.city) or meanings


def _offices(section: Places) -> list[_Office]:
    found: list[_Office] = []
    for office in section.offices:
        name = folded(office.city)
        named = offers(office.city, typed=True)
        read = [_city(meanings) for offer in named for meanings in offer.places]
        alone = frozenset(town for offer in named for town in offer.unread if town in NAMES)
        found.extend(_Office(meanings, frozenset({name}), alone) for meanings in read)
        if not read:
            # Their states are where it most likely is, for want of its own. Its
            # names are as a posting's are read: "Winston-Salem" is two.
            likely = _town(name, tuple(Place(US, state) for state in section.states))
            found.append(_Office(likely, frozenset().union({name}, *(o.unread for o in named))))
    return found


def _states(place: Place) -> frozenset[str | None]:
    if place.charted and place.city is not None and place.city in METRO_STATES:
        return METRO_STATES[place.city]
    return frozenset({place.state})


def _same_place(wanted: Place, offered: Place) -> bool:
    """Whether the two could be one place, or be near enough for a person to judge."""
    if wanted.country != offered.country:
        return False
    if wanted.charted and offered.charted:
        return wanted.city == offered.city
    if Place(wanted.country) in (wanted, offered):
        return True
    # One is a whole state, or a town whose distance from the other is not known.
    return not _states(wanted).isdisjoint(_states(offered))


def _is_named(office: _Office, offer: Offer) -> bool:
    """Whether the posting uses the office's name, and nothing typed tells the two apart."""
    return not (office.names.isdisjoint(offer.unread) and office.alone.isdisjoint(offer.alone))


def _office_suits(office: _Office, offered: Place) -> bool:
    if offered.city in office.names or (not office.meanings and offered.city is None):
        return True
    return any(_same_place(wanted, offered) for wanted in office.meanings)


def _home_suits(home: frozenset[str], states: Sequence[str], offered: Place) -> bool:
    """Whether a remote role limited to ``offered`` is open to someone working from ``home``."""
    if not home:  # nothing they answered says which country they work from
        return True
    if offered.country not in home:
        return False
    return offered.city is not None or offered.state in (None, *states) or not states


@dataclass(frozen=True)
class _Company:
    """A company's name without the ending its registration gives it.

    ``words`` stand between spaces, so that a name is found in another by whole
    words, and ``whole`` is their letters and digits run together.
    """

    words: str
    whole: str


def _company(name: str) -> _Company:
    words = " ".join(
        _COMPANY_ENDINGS.sub("", folded(name[:_LONGEST_COMPANY])).replace(",", " ").split()
    )
    return _Company(f" {words} ", "".join(filter(str.isalnum, words)))


def _same_company(listed: _Company, posted: _Company) -> bool:
    """Whether ``posted``, a company or the name of its board, is the one ``listed``.

    "Acme" is found in "Acme Robotics" by its words. A board's name has none,
    so "acmerobotics" is "Acme Robotics" only where the two are equal whole.
    """
    return bool(listed.whole) and (listed.words in posted.words or listed.whole == posted.whole)


def _listed_companies(section: Places) -> list[_Company]:
    return [_company(name) for name in section.relocate_for]


def _is_listed(listed: Sequence[_Company], name: str) -> bool:
    posted = _company(name)
    return any(_same_company(company, posted) for company in listed)


@dataclass(frozen=True)
class WantedPlaces:
    """Where a person would work, read once and then asked about each posting."""

    # Their own answer and what it reads as, kept out of every repr.
    _section: Places = field(repr=False)
    _companies: list[_Company] = field(repr=False)  # those they would move for
    _offices: list[_Office] = field(repr=False)
    _home: frozenset[str] = field(repr=False)  # the countries they work from

    def suit(self, company: str | None, location: str | None, workplace: str | None = None) -> bool:
        """Whether a posting of ``company`` at ``location`` is somewhere this person would work.

        True, too, when there is no telling: see the module's description. A
        person who said they would move, or whose answer names no way of working at
        all, is sent everything.
        """
        section = self._section
        if section.will_relocate or _is_listed(self._companies, company or ""):
            return True
        if not (section.remote_ok or section.offices or section.relocate_for):
            return True
        read = offers(location or "")
        if workplace == "remote":
            read = [replace(offer, remote=True) for offer in read]
        return not read or any(map(self._suits, read))

    def _suits(self, offer: Offer) -> bool:
        section = self._section
        if any(_is_named(office, offer) for office in self._offices):
            return True
        if not offer.places and (offer.unread or (offer.remote and section.remote_ok)):
            return True
        for offered in chain.from_iterable(offer.places):
            # "Remote - US" is no office somewhere in the country, but "SF, NY,
            # Remote" is a list: two offices and a remote role.
            by_office = not offer.remote or offered.city is not None or len(offer.places) > 1
            if by_office and any(_office_suits(office, offered) for office in self._offices):
                return True
            by_remote = offer.remote or offered.city is None
            if by_remote and section.remote_ok and _home_suits(self._home, section.states, offered):
                return True
        return False


def wanted_places(section: Places) -> WantedPlaces:
    offices = _offices(section)
    home = frozenset(
        {US for _ in section.states}
        | {place.country for office in offices for place in office.meanings}
    )
    return WantedPlaces(section, _listed_companies(section), offices, home)


@dataclass(frozen=True)
class _City:
    """One place typed as an office, or looked for among the leads, as ``_is_near`` looks for it.

    ``names`` are what to look for in a name a posting gives that is not read;
    every name of one set must be there. ``regions`` is where it then may lie.
    """

    places: Meanings
    names: tuple[frozenset[str], ...]
    regions: Meanings


def _cities(typed_places: Iterable[str]) -> list[_City]:
    found: list[_City] = []
    for part in (part for typed_place in typed_places for part in _CHOICE.split(typed_place)):
        offer = _offer(part, typed=True)
        places = tuple(place for meanings in offer.sure for place in _city(meanings))
        areas = tuple(place for place in places if place.charted)
        if offer.unread and not areas:
            # A town ``NAMES`` lacks. Beside a country it reads as the country,
            # and "Reading, UK" is not anywhere in it, so its name decides.
            regions = tuple(replace(place, city=None) for place in places)
            found.append(_City((), (offer.unread,), regions))
            continue
        # "Portland, oregon" is the area's name here, and "Portland" a board's.
        own = {str(area.city).partition(",")[0] for area in areas}
        typed = folded(_STEP.split(part, maxsplit=1)[0])  # "Brooklyn" of "Brooklyn, NY"
        names = tuple(frozenset({name}) for name in {typed, *own} if name)
        states = tuple(Place(area.country, state) for area in areas for state in _states(area))
        found.append(_City(places, names, states))
    return found


def _is_in(wanted: Place, offered: Place) -> bool:
    """Whether ``offered`` is the place asked for, or in the area, state or country asked for."""
    if wanted.charted and offered.charted:
        return (wanted.country, wanted.city) == (offered.country, offered.city)
    return wanted == offered or _holds(wanted, offered)


def _has_words(name: str, text: str) -> bool:
    """Whether ``name`` is whole words of ``text``; no name at all, as of ".", is in nothing."""
    return name != "" and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) is not None


def _is_near(city: _City, offered: Offer) -> bool:
    named = [place for meanings in offered.sure for place in meanings]
    if any(_is_in(place, other) for place in city.places for other in named):
        return True
    # "Boston Seaport, MA" is read as a town of its own: near by the city's
    # name in it, unless the posting puts it in another state or country.
    if not any(
        all(any(_has_words(name, unread) for unread in offered.unread) for name in names)
        for names in city.names
    ):
        return False
    return (
        not city.regions
        or not named
        or any(
            region == other or _holds(region, other) or _holds(other, region)
            for region in city.regions
            for other in named
        )
    )


def _read(location: str) -> list[Offer]:
    return offers(location) if len(location) <= LONGEST_FOR_THE_RANK else []


def _is_near_any(cities: Iterable[_City], offered: Offer) -> bool:
    return any(_is_near(city, offered) for city in cities)


def near_an_office(section: Places, locations: Iterable[str]) -> list[str]:
    """Those of ``locations`` that name a city the person would go to, or its area.

    One longer than ``LONGEST_FOR_THE_RANK`` is not read, and so is not among them.
    """
    cities = _cities(office.city for office in section.offices)
    return [
        location
        for location in locations
        if any(_is_near_any(cities, offer) for offer in _read(location))
    ]


def _says_where(offer: Offer) -> bool:
    return bool(offer.places or offer.unread)


@dataclass(frozen=True)
class FoundPlaces:
    """The places a person looking for one among their leads means.

    ``named`` are what they typed whatever the posting is, and ``if_remote`` the
    others, which are it only for a posting marked as remote: "Austin, TX" is
    no remote place, and a job marked so there is one.
    """

    named: list[str]
    if_remote: list[str]


_REMOTE_WITH_NO_PLACE = Offer(True, (), (), frozenset(), frozenset())


def found_for(typed: str, locations: Iterable[str]) -> FoundPlaces:
    """Those of ``locations`` a person looking for ``typed`` among their leads means.

    A place in or around the city typed, as the rank reads it, or anywhere in
    the state or country typed; or one that holds the words typed, whatever
    they are. One too long to read is found by its words.

    "Remote" finds what is remote, and beside a place only what is remote
    there: "Remote, US" is no office in the country, nor work that is remote
    without saying where. A posting marked as remote is remote at whatever place
    it names, and an empty place stands for one that names none.
    """
    parts = [(part, _offer(part, typed=True)) for part in _CHOICE.split(typed)]
    here = _cities(part for part, read in parts if not read.remote)
    remote_there = _cities(part for part, read in parts if read.remote and _says_where(read))
    remote_anywhere = any(read.remote and not _says_where(read) for _, read in parts)
    words = folded(typed)

    def is_meant(offer: Offer) -> bool:
        return _is_near_any(here, offer) or (
            offer.remote and (remote_anywhere or _is_near_any(remote_there, offer))
        )

    named: list[str] = []
    if_remote: list[str] = []
    for location in locations:
        read = _read(location)
        if any(map(is_meant, read)) or _has_words(words, folded(location)):
            named.append(location)
        elif any(
            is_meant(replace(offer, remote=True)) for offer in read or [_REMOTE_WITH_NO_PLACE]
        ):
            if_remote.append(location)
    return FoundPlaces(named, if_remote)


def would_move_for(section: Places, companies: Iterable[str]) -> list[str]:
    """Those of ``companies`` the person listed to move for, as ``WantedPlaces`` reads them."""
    listed = _listed_companies(section)
    return [company for company in companies if _is_listed(listed, company)]
