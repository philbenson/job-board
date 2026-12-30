"""Which places a person would work in, against the ways boards write them. All invented."""

import time
from typing import Any

import pytest
from search_examples import CITIES, COMPANIES

from job_board.job_search.place_names import NAMES, folded
from job_board.job_search.places import (
    LONGEST_FOR_THE_RANK,
    found_for,
    near_an_office,
    offers,
    wanted_places,
)
from job_board.profiles.sections import Places


def answer(
    *cities: str,
    remote: bool = False,
    states: tuple[str, ...] = (),
    moves: bool = False,
    moves_for: tuple[str, ...] = (),
) -> Places:
    body: dict[str, Any] = {
        "remote_ok": remote,
        "offices": [{"city": city, "days_a_week": 3} for city in cities],
        "states": list(states),
        "will_relocate": moves,
        "relocate_for": list(moves_for),
    }
    return Places.model_validate(body)


def place_suits(
    section: Places, company: str | None, location: str | None, workplace: str | None = None
) -> bool:
    return wanted_places(section).suit(company, location, workplace)


REMOTE_IN_MA = answer(remote=True, states=("MA",))
NEW_YORK = answer("New York")
NEW_YORK_OR_REMOTE = answer("NYC", remote=True, states=("NY", "NJ"))
PORTLAND_OREGON = answer("Portland, OR")
LONDON = answer("London", remote=True)
PERTH = answer("Perth, WA", remote=True)
ASHEVILLE = answer("Asheville")  # a city the list of names lacks

KEPT = [
    # Remote, for someone who takes it.
    (REMOTE_IN_MA, "Remote"),
    (REMOTE_IN_MA, "Remote - US"),
    (REMOTE_IN_MA, "US-Remote"),
    (REMOTE_IN_MA, "Remote, United States"),
    (REMOTE_IN_MA, "REMOTE IN US"),
    (REMOTE_IN_MA, "Work from home"),
    (REMOTE_IN_MA, "Anywhere in the U.S."),
    (REMOTE_IN_MA, "United States"),
    (REMOTE_IN_MA, "Various locations, United States"),
    (REMOTE_IN_MA, "Remote (North America)"),
    (REMOTE_IN_MA, "Remote - US or Canada"),
    (REMOTE_IN_MA, "Canada; Remote"),
    (REMOTE_IN_MA, "Remote - CA, MA, NY, or TX"),
    (REMOTE_IN_MA, "Remote - Massachusetts"),
    (REMOTE_IN_MA, "Hybrid / Remote, Boston, MA"),  # a choice of the two
    (REMOTE_IN_MA, "Boston, MA - Hybrid - Remote"),
    (REMOTE_IN_MA, "Hybrid remote"),  # says nothing of where
    # Remote, but for one state.
    (REMOTE_IN_MA, "Remote not available in CO"),
    (REMOTE_IN_MA, "This role is remote not offered in CO"),
    (REMOTE_IN_MA, "US-Remote-CT"),  # a time zone
    (NEW_YORK, "Bos\u200bton or New\u00ad York"),
    (REMOTE_IN_MA, "Remote - New England"),
    (REMOTE_IN_MA, "Remote OK"),
    (REMOTE_IN_MA, "Remote (OK)"),
    (answer(remote=True, states=("OK",)), "Remote - OK, TX"),
    (answer(remote=True, states=("WA",)), "Remote - Washington State"),
    (REMOTE_IN_MA, "London or Remote"),
    (REMOTE_IN_MA, "New York, NY or Remote"),
    (REMOTE_IN_MA, "Austin, TX (Remote)"),  # the team's city as likely as a limit
    (REMOTE_IN_MA, "Remote - Pacific time"),  # a limit in words is not read
    # A time zone as American boards write it, as likely as the place of two letters.
    (REMOTE_IN_MA, "Remote (PT)"),
    (REMOTE_IN_MA, "Remote - PT"),
    (REMOTE_IN_MA, "Remote, PT"),
    (REMOTE_IN_MA, "Remote (MT / PT)"),
    (REMOTE_IN_MA, "Remote (CT)"),
    (REMOTE_IN_MA, "Remote (PT, MT, CT, ET)"),
    (REMOTE_IN_MA, "Remote (PST, CT)"),
    (REMOTE_IN_MA, "Remote - US (PT)"),
    (answer("Lisbon", remote=True), "Remote - PT"),
    (answer(remote=True, states=("CT",)), "Remote, CT"),
    (answer(remote=True, states=("CT",)), "Remote - NY, NJ, CT"),
    (answer(remote=True), "Remote - Texas"),  # no state of theirs to hold against it
    (answer(remote=True), "Remote - Germany"),
    (LONDON, "Remote - UK"),
    # "Perth, WA" typed is Perth in Australia or a town in Washington State.
    (PERTH, "Remote - Australia"),
    (PERTH, "Remote - US"),
    (LONDON, "Remote, EMEA"),
    # A city they would go to, however it is written.
    (NEW_YORK, "New York, NY"),
    (NEW_YORK, "New York, New York, United States"),
    (NEW_YORK, "US, NY, New York"),
    (NEW_YORK, "US-NY-New York"),
    (NEW_YORK, "NYC"),
    (NEW_YORK, "New York NY"),
    (NEW_YORK, "Greater New York City Area"),
    (NEW_YORK, "Brooklyn, NY"),
    (NEW_YORK, "Hoboken, NJ"),
    (NEW_YORK, "Stamford, CT"),
    (NEW_YORK, "Westport, Connecticut"),
    (answer("Stamford, CT"), "New York, NY"),
    (answer("Tulsa"), "Tulsa, OK"),
    (NEW_YORK, "New York, Buffalo"),
    (NEW_YORK, "New York, NY (HQ)"),
    (NEW_YORK, "San Francisco, CA; New York, NY"),
    (NEW_YORK, "SF / NYC"),
    (NEW_YORK, "London, Berlin, New York"),
    (NEW_YORK, "New York or Remote"),
    (NEW_YORK, "New York (Remote)"),
    (NEW_YORK, "NY"),
    (NEW_YORK, "United States"),
    (NEW_YORK, "Yonkers, NY"),  # not listed, so perhaps next door
    # Remote is one more choice in a list of offices.
    (NEW_YORK, "SF, NY, Remote"),
    (NEW_YORK, "SF, NY, SEA, Remote-US"),
    (NEW_YORK, "US-SF, US-NY, US-Remote"),
    (answer("San Francisco Bay Area"), "Oakland, CA"),
    (answer("Washington, D.C."), "Washington, DC"),
    (answer("Washington DC"), "Arlington, Virginia"),
    (answer("Chicago"), "Hybrid - Chicago"),
    (answer("Chicago"), "On-site, Chicago, IL"),
    (PORTLAND_OREGON, "Portland"),
    (PORTLAND_OREGON, "Portland, Oregon"),
    (PORTLAND_OREGON, "Portland, OR and Seattle, WA"),
    (answer("Portland"), "Portland, Maine"),  # they did not say which
    (answer("Montréal"), "Montreal, QC"),
    (answer("Bangalore"), "Bengaluru, Karnataka, India"),
    (answer("Manchester"), "Manchester, NH"),
    (LONDON, "London, United Kingdom"),
    (LONDON, "London, England, UK"),
    (ASHEVILLE, "Asheville"),
    (ASHEVILLE, "Asheville, NC"),
    (ASHEVILLE, "Boston, Asheville"),
    (ASHEVILLE, "North Carolina"),
    (answer("Winston-Salem"), "Winston-Salem, NC"),
    (NEW_YORK, "Remote in Ohio or New York"),
    (answer("Asheville", states=("NC",)), "Black Mountain, NC"),
    # Nothing here to read.
    (NEW_YORK, None),
    (NEW_YORK, "  "),
    (NEW_YORK, "Hybrid"),
    (NEW_YORK, "Multiple Locations"),
    (NEW_YORK, "Springfield"),
    (NEW_YORK, "Building 7"),
    (NEW_YORK, "Boston or Springfield"),
]

LEFT_OUT = [
    (REMOTE_IN_MA, "Boston, MA"),  # an office, and they named none
    (REMOTE_IN_MA, "New York, NY"),
    (REMOTE_IN_MA, "Sausalito, CA"),
    (REMOTE_IN_MA, "California"),
    (REMOTE_IN_MA, "Remote - Texas"),
    (REMOTE_IN_MA, "Remote (CA, NY, or WA only)"),
    (REMOTE_IN_MA, "Remote - Canada"),
    # Beside another place, or for an office, the two letters are only the place.
    (REMOTE_IN_MA, "Remote - NY, NJ, CT"),
    (REMOTE_IN_MA, "Remote (MT, WY, ID)"),
    (REMOTE_IN_MA, "Remote - ES, PT"),
    (REMOTE_IN_MA, "Lisbon, PT"),
    (REMOTE_IN_MA, "Remote - NO"),  # Norway in capitals
    # The word is there to say that the work is not remote.
    (REMOTE_IN_MA, "Boston, MA (not remote)"),
    (REMOTE_IN_MA, "Boston, MA (Non-Remote)"),
    (REMOTE_IN_MA, "Boston, MA - Remote not available"),
    (REMOTE_IN_MA, "Boston, MA. Remote: No"),
    (REMOTE_IN_MA, "No remote; Boston, MA"),
    (REMOTE_IN_MA, "Hybrid remote in Boston, MA"),
    (REMOTE_IN_MA, "Remote - OK, TX"),  # in a list, it is Oklahoma
    (REMOTE_IN_MA, "Remote - Oklahoma"),
    (REMOTE_IN_MA, "Tulsa, OK"),
    (REMOTE_IN_MA, "Remote - UK"),
    (REMOTE_IN_MA, "London (Remote)"),
    (REMOTE_IN_MA, "Remote, EMEA"),
    (REMOTE_IN_MA, "Remote - Central America"),
    (REMOTE_IN_MA, "Remote - Washington State"),  # not the capital
    (NEW_YORK, "Remote"),
    (NEW_YORK, "Remote - US"),
    (NEW_YORK, "Remote OK"),
    # One remote place, and no list with an office in it.
    (NEW_YORK, "US-Remote-CT"),
    (NEW_YORK, "US - Remote - CT"),
    (NEW_YORK, "United States - Remote (CT)"),
    (NEW_YORK, "Hartford, CT"),
    (NEW_YORK, "Remote - New Jersey"),
    (NEW_YORK, "Remote, New York State, USA"),  # one place, however it is written
    (NEW_YORK, "SF, Seattle, Remote"),
    (NEW_YORK, "San Francisco, CA; Austin, TX"),
    (NEW_YORK, "Hybrid - Chicago"),
    (NEW_YORK, "Buffalo, NY"),
    (NEW_YORK, "London, United Kingdom"),
    (NEW_YORK, "Naperville, IL"),
    (NEW_YORK, "Texas"),
    (NEW_YORK, "Canada"),
    (NEW_YORK, "Shoreditch, London"),
    (NEW_YORK_OR_REMOTE, "Remote - Texas"),
    (NEW_YORK_OR_REMOTE, "Toronto, ON"),
    (NEW_YORK_OR_REMOTE, "Toronto, CA"),
    (NEW_YORK_OR_REMOTE, "Berlin, DE"),
    (NEW_YORK_OR_REMOTE, "São Paulo, Brazil"),
    (PORTLAND_OREGON, "Portland, ME"),
    (answer("London, UK"), "New London, CT"),
    (LONDON, "Remote - US"),
    (LONDON, "Manchester, England"),
    (ASHEVILLE, "Boston, MA"),
    (ASHEVILLE, "Akron, OH"),
    (ASHEVILLE, "Asheboro, North Carolina"),
]


@pytest.mark.parametrize(("places", "location"), KEPT)
def test_keeps_a_place_that_suits_or_cannot_be_read(places: Places, location: str | None) -> None:
    assert place_suits(places, "Example Co", location)


@pytest.mark.parametrize(("places", "location"), LEFT_OUT)
def test_leaves_out_a_place_that_is_clearly_somewhere_else(places: Places, location: str) -> None:
    assert not place_suits(places, "Example Co", location)
    # Nor is any of these marked as near, which would contradict the search.
    assert near_an_office(places, [location]) == []


@pytest.mark.parametrize(
    ("typed", "location", "kept"),
    [
        (city.typed, location, location not in city.elsewhere)
        for city in CITIES
        for location in (*city.near, *city.untold, *city.elsewhere)
    ],
)
def test_the_search_keeps_what_the_table_the_rank_is_held_to_says(
    typed: str, location: str, kept: bool
) -> None:
    assert place_suits(answer(typed), "Example Co", location) is kept


@pytest.mark.parametrize(
    ("city", "code", "country"),
    [
        ("Perth", "WA", "Australia"),
        ("Adelaide", "SA", "Australia"),
        ("Chennai", "TN", "India"),
        ("Gurugram", "HR", "India"),
        ("Monterrey", "N.L.", "Mexico"),
        ("Bogotá", "D.C.", "Colombia"),
        ("Montevideo", "MO", "Uruguay"),
        ("Cork", "CO", "Ireland"),
        ("Berlin", "BE", "Germany"),
        ("Madrid", "MD", "Spain"),
        ("Barcelona", "CT", "Spain"),
        ("Málaga", "MA", "Spain"),
        ("Milano", "MI", "Italy"),
        ("Amsterdam", "NH", "Netherlands"),
        ("Utrecht", "UT", "Netherlands"),
        ("Geneva", "GE", "Switzerland"),
        ("Stockholm", "AB", "Sweden"),
        ("Kraków", "MA", "Poland"),
        ("Abu Dhabi", "AZ", "United Arab Emirates"),
        ("Lagos", "LA", "Nigeria"),
        ("Karachi", "SD", "Pakistan"),
        ("Ho Chi Minh City", "SG", "Vietnam"),
    ],
)
def test_a_city_abroad_beside_its_own_regions_code_is_still_that_city(
    city: str, code: str, country: str
) -> None:
    by_code, by_country = f"{city}, {code}", f"{city}, {country}"

    for typed, posted in [(by_country, by_code), (by_code, by_country)]:
        assert place_suits(answer(typed), "Example Co", posted)
        assert near_an_office(answer(typed), [posted]) == [posted]


@pytest.mark.parametrize(
    "places",
    [REMOTE_IN_MA, answer(remote=True), NEW_YORK_OR_REMOTE],
    ids=["another state", "no state given", "an office elsewhere"],
)
def test_a_posting_marked_remote_is_remote_whatever_office_its_place_names(places: Places) -> None:
    # A source that marks the way of working apart writes the team's city here.
    assert place_suits(places, "Example Co", "Texas - Austin", "remote")


@pytest.mark.parametrize("workplace", ["hybrid", "on-site", None])
def test_any_other_mark_leaves_the_place_to_speak_for_itself(workplace: str | None) -> None:
    assert not place_suits(REMOTE_IN_MA, "Example Co", "Texas - Austin", workplace)
    assert place_suits(REMOTE_IN_MA, "Example Co", "Remote - US", workplace)


def test_a_posting_marked_remote_is_still_held_to_the_places_it_is_limited_to() -> None:
    assert not place_suits(REMOTE_IN_MA, "Example Co", "Texas", "remote")
    assert not place_suits(REMOTE_IN_MA, "Example Co", "London, UK", "remote")
    # One offer of the list suits, and the mark speaks for all of them.
    assert place_suits(REMOTE_IN_MA, "Example Co", "Texas; Chicago, IL", "remote")


@pytest.mark.parametrize("times", [100, 4_000])
def test_a_place_that_runs_on_is_not_read(times: int) -> None:
    # Reading it would split it at every word, again for each split, and take hours.
    assert place_suits(REMOTE_IN_MA, "Example Co", "CA " * times)


def test_the_rank_reads_no_place_past_its_longest() -> None:
    longest = "New York, NY".ljust(LONGEST_FOR_THE_RANK)
    assert near_an_office(NEW_YORK, [longest, f"{longest} "]) == [longest]


def test_a_long_list_of_places_is_read_to_its_end() -> None:
    offices = ", ".join(["Austin, TX", "Chicago, IL"] * 40)
    assert not place_suits(NEW_YORK, "Example Co", offices)
    assert place_suits(NEW_YORK, "Example Co", f"{offices}, New York, NY")


def test_keeps_every_place_for_someone_who_would_move() -> None:
    assert place_suits(answer("New York", moves=True), None, "Berlin, Germany")


def test_keeps_every_place_when_the_answer_names_no_way_of_working() -> None:
    assert place_suits(answer(states=("MA",)), None, "Berlin, Germany")


@pytest.mark.parametrize("company", ["Ottermere", "Ottermere, Inc.", "Ottermere Analytics"])
def test_keeps_any_place_for_a_company_they_would_move_for(company: str) -> None:
    places = answer("New York", moves_for=("Ottermere LLC",))
    assert place_suits(places, company, "Austin, TX")


@pytest.mark.parametrize(("listed", "company", "same"), COMPANIES)
def test_knows_a_company_by_the_table_the_rank_is_held_to(
    listed: str, company: str, same: bool
) -> None:
    places = answer("New York", moves_for=(listed,))
    assert place_suits(places, company, "Austin, TX") is same


@pytest.mark.parametrize("company", ["Otter", "Ottermerely", None])
def test_holds_every_other_company_to_their_places(company: str | None) -> None:
    places = answer("New York", moves_for=("Ottermere LLC",))
    assert not place_suits(places, company, "Austin, TX")
    assert place_suits(places, company, "New York, NY")


@pytest.mark.parametrize("run", ["-", "-co", "-llc-"])
def test_a_company_named_with_a_long_run_of_marks_is_read_at_once(run: str) -> None:
    # A board sends the name at any length, and one pattern at work holds up every other person.
    places = answer("New York", moves_for=("Ottermere LLC",))
    started = time.monotonic()
    assert not place_suits(places, f"Otter{run * (20_000 // len(run))}x", "Austin, TX")
    assert time.monotonic() - started < 1


PENNSYLVANIAN = (
    *("Philadelphia, PA", "Conshohocken, PA"),
    *("King of Prussia, PA", "Pittsburgh, Pennsylvania"),
)
LISTED = (
    *PENNSYLVANIAN,
    *("New York, NY", "Jersey City, NJ", "Buffalo, NY"),
    *("Remote", "Remote - US", "Berlin, Germany", "Work remotely"),
    *("Boston, MA", "Boston, MA (Remote)", "St. John's"),
)
REMOTE = ["Remote", "Remote - US", "Work remotely", "Boston, MA (Remote)"]


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("Philly", ["Philadelphia, PA", "King of Prussia, PA"]),
        ("PA", list(PENNSYLVANIAN)),
        ("pennsylvania", list(PENNSYLVANIAN)),
        ("New York", ["New York, NY", "Jersey City, NJ"]),  # the city, as everywhere here
        ("new york state", ["New York, NY", "Buffalo, NY"]),
        ("germany", ["Berlin, Germany"]),
        ("conshohocken", ["Conshohocken, PA"]),
        # Said beside a place, the word keeps to the remote work there.
        ("REMOTE", REMOTE),
        ("Remote, US", ["Remote - US", "Boston, MA (Remote)"]),
        ("remote (Boston)", ["Boston, MA (Remote)"]),
        ("Boston, MA or Remote", [*REMOTE[:3], "Boston, MA", "Boston, MA (Remote)"]),
        ("Berlin or Pittsburgh", ["Pittsburgh, Pennsylvania", "Berlin, Germany"]),
        ("phila", []),  # whole words only
        ("an", []),
        ("st johns", ["St. John's"]),
        ("Bos\u200bton", ["Boston, MA", "Boston, MA (Remote)"]),
        (".", []),
    ],
)
def test_a_place_looked_for_among_the_leads(typed: str, found: list[str]) -> None:
    assert found_for(typed, LISTED).named == found


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("Remote", ["Austin, TX", "Toronto, Canada", "Austin, TX; " * 100, "Hybrid", ""]),
        ("Remote, Austin", ["Austin, TX"]),
        ("Remote, US", ["Austin, TX"]),
        ("Boston or Remote", ["Austin, TX", "Toronto, Canada", "Austin, TX; " * 100, "Hybrid", ""]),
        ("Austin", []),  # found whatever the posting is, or not at all
        ("Boston", []),
    ],
)
def test_a_posting_marked_remote_is_looked_for_as_remote_at_its_place(
    typed: str, found: list[str]
) -> None:
    listed = [
        "Austin, TX",
        "Toronto, Canada",
        "Austin, TX; " * 100,
        "Hybrid",
        "",
        "Remote - Boston",
    ]

    assert found_for(typed, listed).if_remote == found


@pytest.mark.parametrize(
    ("typed", "posted"),
    [
        *(("austin tx", "Austin, TX"), ("boston ma", "Boston, MA"), ("Boston Ma", "Boston, MA")),
        *(("jersey city nj", "Jersey City, NJ"), ("syracuse ny", "Syracuse, NY")),
        *(("new york ny", "New York, NY"), ("portland me", "Portland, ME")),
        ("london uk", "London, UK"),
    ],
)
def test_a_state_typed_in_small_letters_after_its_city_is_read(typed: str, posted: str) -> None:
    places = answer(typed)

    assert place_suits(places, "Otter Hill", posted)
    assert not place_suits(places, "Otter Hill", "Omaha, NE")
    assert near_an_office(places, [posted, "Omaha, NE"]) == [posted]
    assert found_for(typed, [posted, "Omaha, NE"]).named == [posted]


@pytest.mark.parametrize("typed", ["near me", "work in", "in or on", "remote ok"])
def test_small_words_a_person_types_name_no_state(typed: str) -> None:
    elsewhere = ["Portland, ME", "Gary, IN", "Salem, OR", "Tulsa, OK"]

    assert found_for(typed, elsewhere).named == []
    assert near_an_office(answer(typed), elsewhere) == []


def test_a_posting_that_writes_its_state_in_small_letters_is_not_read() -> None:
    assert [offer.unread for offer in offers("boston ma")] == [{"boston ma"}]


def test_a_place_too_long_to_read_is_found_by_its_words_alone() -> None:
    long = "Philadelphia, PA".ljust(LONGEST_FOR_THE_RANK + 1)

    assert found_for("philadelphia", [long]).named == [long]
    assert found_for("Philly", [long]).named == []


def test_a_place_of_marks_out_of_order_is_read_in_no_time() -> None:
    started = time.monotonic()
    folded("Berlin" + "\u0327\u0591" * 200_000)
    assert time.monotonic() - started < 5  # it takes far less than a second, or minutes


def test_reads_every_name_it_lists() -> None:
    read = {name for name in NAMES if any(offer.sure for offer in offers(name))}

    # Small words until they are in capitals.
    assert NAMES.keys() - read == {"at", "in", "no", "on", "or"}
