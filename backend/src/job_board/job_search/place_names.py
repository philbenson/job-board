"""The place names this code can read, and what each may mean.

Invariant: ``NAMES`` gives every meaning a name has here, never one guess:
"New York" is a city and a state, "CA" is California and Canada, "Portland" is
two cities. Names are folded, without accents or full stops, as ``folded``
writes them.

A US city is a whole metropolitan area, so Oakland and San Francisco are one
place, and only areas far from each other are listed. A suburb left out is
read as a town of its state, which ``places`` gives the benefit of the doubt.
Abroad, this knows countries, some of their regions and their main cities.
"""

import unicodedata
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field

from job_board.text.unseen_characters import UNSEEN


@dataclass(frozen=True)
class Place:
    """A country, a US state in it, or a city in either: each narrower than the one before."""

    country: str
    state: str | None = None
    city: str | None = None
    # Whether this code knows the city, and so knows which others it is far from.
    charted: bool = False


US = "US"

# A city near Los Angeles, and the province of Canada, whose code is California's.
# "Ontario" alone and "London, Ontario" are the province.
ONTARIO_CA = "ontario ca"

STATES: Mapping[str, str] = {
    "AL": "alabama",
    "AK": "alaska",
    "AZ": "arizona",
    "AR": "arkansas",
    "CA": "california",
    "CO": "colorado",
    "CT": "connecticut",
    "DE": "delaware",
    "DC": "district of columbia",
    "FL": "florida",
    "GA": "georgia",
    "HI": "hawaii",
    "ID": "idaho",
    "IL": "illinois",
    "IN": "indiana",
    "IA": "iowa",
    "KS": "kansas",
    "KY": "kentucky",
    "LA": "louisiana",
    "ME": "maine",
    "MD": "maryland",
    "MA": "massachusetts",
    "MI": "michigan",
    "MN": "minnesota",
    "MS": "mississippi",
    "MO": "missouri",
    "MT": "montana",
    "NE": "nebraska",
    "NV": "nevada",
    "NH": "new hampshire",
    "NJ": "new jersey",
    "NM": "new mexico",
    "NY": "new york",
    "NC": "north carolina",
    "ND": "north dakota",
    "OH": "ohio",
    "OK": "oklahoma",
    "OR": "oregon",
    "PA": "pennsylvania",
    "RI": "rhode island",
    "SC": "south carolina",
    "SD": "south dakota",
    "TN": "tennessee",
    "TX": "texas",
    "UT": "utah",
    "VT": "vermont",
    "VA": "virginia",
    "WA": "washington",
    "WV": "west virginia",
    "WI": "wisconsin",
    "WY": "wyoming",
}


@dataclass(frozen=True)
class Metro:
    """One metropolitan area: its name, then the names boards use for it, by state.

    A state with no name is one the area reaches into, where no town is listed.
    The city's name beside that state is still the city, and a town there is as
    likely to be in the area as one in the city's own state.
    """

    name: str
    names: Mapping[str, tuple[str, ...]]


METROS = (
    Metro(
        "new york",
        {
            "NY": (
                *("new york", "new york city", "nyc", "manhattan"),
                *("brooklyn", "queens", "bronx", "staten island", "long island city"),
            ),
            "NJ": ("jersey city", "hoboken", "newark"),
            "CT": ("stamford", "greenwich", "norwalk", "westport", "darien", "bridgeport"),
        },
    ),
    Metro(
        "san francisco",
        {
            "CA": (
                *("san francisco", "sf", "san francisco bay", "bay", "sf bay", "silicon valley"),
                *("south san francisco", "oakland", "berkeley", "san jose", "palo alto"),
                *("mountain view", "menlo park", "redwood city", "sunnyvale", "santa clara"),
                *("cupertino", "san mateo", "fremont", "foster city"),
            )
        },
    ),
    Metro(
        "los angeles",
        {
            "CA": (
                *("los angeles", "la", "santa monica", "culver city", "burbank", "pasadena"),
                *("el segundo", "long beach", "glendale", "irvine", ONTARIO_CA),
                *("west la", "east la", "south la"),
            )
        },
    ),
    Metro(
        "washington",
        {
            "DC": ("washington", "washington dc", "dc", "dmv"),
            "VA": ("arlington", "alexandria", "mclean", "reston", "tysons", "herndon"),
            "MD": ("bethesda", "silver spring", "rockville"),
        },
    ),
    Metro("boston", {"MA": ("boston", "cambridge", "somerville", "waltham"), "NH": ()}),
    Metro("chicago", {"IL": ("chicago", "evanston"), "IN": (), "WI": ()}),
    Metro("seattle", {"WA": ("seattle", "bellevue", "redmond", "kirkland")}),
    Metro("san diego", {"CA": ("san diego",)}),
    Metro("sacramento", {"CA": ("sacramento",)}),
    Metro("fresno", {"CA": ("fresno",)}),
    Metro("austin", {"TX": ("austin",)}),
    Metro(
        "dallas",
        {"TX": ("dallas", "fort worth", "dfw", "plano", "irving", "frisco", "arlington")},
    ),
    Metro("houston", {"TX": ("houston",)}),
    Metro("san antonio", {"TX": ("san antonio",)}),
    Metro("el paso", {"TX": ("el paso",)}),
    Metro("denver", {"CO": ("denver", "boulder", "aurora")}),
    Metro("colorado springs", {"CO": ("colorado springs",)}),
    Metro("atlanta", {"GA": ("atlanta", "alpharetta")}),
    Metro("savannah", {"GA": ("savannah",)}),
    Metro("miami", {"FL": ("miami", "fort lauderdale", "ft lauderdale", "boca raton")}),
    Metro("orlando", {"FL": ("orlando",)}),
    Metro("tampa", {"FL": ("tampa", "tampa bay", "st petersburg", "clearwater")}),
    Metro("jacksonville", {"FL": ("jacksonville",)}),
    Metro(
        "philadelphia",
        {"PA": ("philadelphia", "philly", "king of prussia"), "NJ": (), "DE": ()},
    ),
    Metro("pittsburgh", {"PA": ("pittsburgh",)}),
    Metro("baltimore", {"MD": ("baltimore",)}),
    Metro("richmond", {"VA": ("richmond",)}),
    Metro("norfolk", {"VA": ("norfolk", "virginia beach")}),
    Metro("raleigh", {"NC": ("raleigh", "durham", "chapel hill", "research triangle park")}),
    Metro("charlotte", {"NC": ("charlotte",), "SC": ()}),
    Metro("charleston", {"SC": ("charleston",)}),
    Metro("nashville", {"TN": ("nashville",)}),
    Metro("memphis", {"TN": ("memphis",), "MS": (), "AR": ()}),
    Metro("louisville", {"KY": ("louisville",), "IN": ()}),
    Metro("cincinnati", {"OH": ("cincinnati",), "KY": (), "IN": ()}),
    Metro("columbus", {"OH": ("columbus",)}),
    Metro("cleveland", {"OH": ("cleveland",)}),
    Metro("detroit", {"MI": ("detroit", "ann arbor")}),
    Metro("grand rapids", {"MI": ("grand rapids",)}),
    Metro("indianapolis", {"IN": ("indianapolis",)}),
    Metro("milwaukee", {"WI": ("milwaukee",)}),
    Metro("madison", {"WI": ("madison",)}),
    Metro(
        "minneapolis",
        {"MN": ("minneapolis", "st paul", "saint paul", "twin cities"), "WI": ()},
    ),
    Metro("st louis", {"MO": ("st louis", "saint louis"), "IL": ()}),
    Metro("kansas city", {"MO": ("kansas city",), "KS": ("kansas city", "overland park")}),
    Metro("omaha", {"NE": ("omaha",), "IA": ()}),
    Metro("des moines", {"IA": ("des moines",)}),
    Metro("oklahoma city", {"OK": ("oklahoma city",)}),
    Metro("tulsa", {"OK": ("tulsa",)}),
    Metro("new orleans", {"LA": ("new orleans",)}),
    Metro("birmingham", {"AL": ("birmingham",)}),
    Metro("huntsville", {"AL": ("huntsville",)}),
    Metro("salt lake city", {"UT": ("salt lake city", "slc", "lehi", "provo")}),
    Metro("phoenix", {"AZ": ("phoenix", "scottsdale", "tempe", "chandler", "mesa")}),
    Metro("tucson", {"AZ": ("tucson",)}),
    Metro("las vegas", {"NV": ("las vegas",)}),
    Metro("reno", {"NV": ("reno",)}),
    Metro("albuquerque", {"NM": ("albuquerque",)}),
    Metro("boise", {"ID": ("boise",)}),
    Metro("portland, oregon", {"OR": ("portland", "beaverton", "hillsboro"), "WA": ()}),
    Metro("portland, maine", {"ME": ("portland",)}),
    Metro("spokane", {"WA": ("spokane",)}),
    Metro("honolulu", {"HI": ("honolulu",)}),
    Metro("anchorage", {"AK": ("anchorage",)}),
    Metro("buffalo", {"NY": ("buffalo",)}),
    Metro("rochester", {"NY": ("rochester",)}),
    Metro("hartford", {"CT": ("hartford",)}),
    Metro("providence", {"RI": ("providence",), "MA": ()}),
    Metro("burlington", {"VT": ("burlington",)}),
)


@dataclass(frozen=True)
class Country:
    """A country: its two-letter code, its part of the world, and the names found there.

    ``names`` are the country's own and its regions'; every one reads as the
    country. The code is a name too, whatever else it spells.

    ``codes`` are the codes boards write after ``cities`` for the region each is
    in, where the same letters name a state or another country here: "WA" after
    "Perth" may be Western Australia. One that names nothing else needs no entry.
    """

    code: str
    area: str
    names: tuple[str, ...]
    cities: tuple[str, ...] = field(default=())
    codes: tuple[str, ...] = field(default=())


COUNTRIES = (
    Country(
        US,
        "north america",
        # New England is six states, read as the whole country.
        ("united states", "united states of america", "usa", "america", "new england"),
    ),
    Country(
        "CA",
        "north america",
        (
            *("canada", "ontario", "on", "quebec", "qc", "british columbia", "bc", "alberta"),
            *("ab", "manitoba", "mb", "nova scotia", "ns", "new brunswick", "saskatchewan"),
            ONTARIO_CA,
        ),
        (
            *("toronto", "montreal", "vancouver", "ottawa", "calgary", "edmonton", "waterloo"),
            *("winnipeg", "halifax", "quebec city"),
        ),
    ),
    Country(
        "MX",
        "latin america",
        ("mexico",),
        ("mexico city", "guadalajara", "monterrey"),
        ("nl",),  # Nuevo León
    ),
    Country("BR", "latin america", ("brazil", "brasil"), ("sao paulo", "rio de janeiro")),
    Country(
        "AR",
        "latin america",
        ("argentina",),
        ("buenos aires", "cordoba", "rosario", "mendoza"),
    ),
    Country("CO", "latin america", ("colombia",), ("bogota", "medellin"), ("dc",)),
    Country("CL", "latin america", ("chile",), ("santiago",)),
    Country("PE", "latin america", ("peru",), ("lima",)),
    Country("UY", "latin america", ("uruguay",), ("montevideo",), ("mo",)),
    Country("CR", "latin america", ("costa rica",)),
    Country(
        "GB",
        "europe",
        (
            *("united kingdom", "uk", "great britain", "britain", "england", "scotland"),
            *("wales", "northern ireland"),
        ),
        (
            *("london", "manchester", "birmingham", "edinburgh", "glasgow", "bristol", "leeds"),
            *("belfast", "cambridge", "oxford", "cardiff", "liverpool"),
        ),
    ),
    Country("IE", "europe", ("ireland",), ("dublin", "cork", "galway", "limerick"), ("co",)),
    Country("FR", "europe", ("france",), ("paris", "lyon", "nantes", "toulouse", "lille")),
    Country(
        "DE",
        "europe",
        ("germany", "deutschland"),
        (
            *("berlin", "munich", "hamburg", "frankfurt", "cologne", "stuttgart"),
            *("leipzig", "dresden", "nuremberg", "hannover"),
        ),
        ("be",),
    ),
    Country(
        "ES",
        "europe",
        ("spain", "espana"),
        ("madrid", "barcelona", "valencia", "malaga"),
        ("md", "ct", "ma"),  # Madrid, Catalonia, the province of Málaga
    ),
    Country("PT", "europe", ("portugal",), ("lisbon", "porto", "braga")),
    Country("IT", "europe", ("italy", "italia"), ("milan", "rome", "turin"), ("mi",)),
    Country(
        "NL",
        "europe",
        ("netherlands", "holland"),
        ("amsterdam", "rotterdam", "utrecht", "eindhoven", "hague"),
        ("nh", "ut"),  # North Holland, Utrecht
    ),
    Country("BE", "europe", ("belgium",), ("brussels", "antwerp", "ghent")),
    Country("LU", "europe", ("luxembourg",)),
    Country(
        "CH",
        "europe",
        ("switzerland",),
        ("zurich", "geneva", "lausanne", "basel"),
        ("ge",),
    ),
    Country("AT", "europe", ("austria",), ("vienna",)),
    Country("SE", "europe", ("sweden",), ("stockholm", "gothenburg", "malmo"), ("ab",)),
    Country("NO", "europe", ("norway",), ("oslo",)),
    Country("DK", "europe", ("denmark",), ("copenhagen", "aarhus")),
    Country("FI", "europe", ("finland",), ("helsinki",)),
    Country("EE", "europe", ("estonia",), ("tallinn",)),
    Country("LV", "europe", ("latvia",), ("riga",)),
    Country("LT", "europe", ("lithuania",), ("vilnius", "kaunas")),
    Country(
        "PL",
        "europe",
        ("poland", "polska"),
        ("warsaw", "krakow", "wroclaw", "gdansk"),
        ("ma",),  # Lesser Poland, whose code is a number now and was this until 2018
    ),
    Country("CZ", "europe", ("czechia", "czech republic"), ("prague", "brno")),
    Country("SK", "europe", ("slovakia",), ("bratislava",)),
    Country("HU", "europe", ("hungary",), ("budapest",)),
    Country("RO", "europe", ("romania",), ("bucharest", "cluj")),
    Country("BG", "europe", ("bulgaria",), ("sofia",)),
    Country("GR", "europe", ("greece",), ("athens",)),
    Country("HR", "europe", ("croatia",), ("zagreb",)),
    Country("RS", "europe", ("serbia",), ("belgrade",)),
    Country("UA", "europe", ("ukraine",), ("kyiv", "lviv")),
    Country("TR", "europe", ("turkey", "turkiye"), ("istanbul", "ankara")),
    Country("GE", "europe", ("georgia",), ("tbilisi",)),
    Country("IL", "middle east", ("israel",), ("tel aviv", "jerusalem", "haifa")),
    Country(
        "AE",
        "middle east",
        ("united arab emirates", "uae"),
        ("dubai", "abu dhabi"),
        ("az",),  # Abu Dhabi
    ),
    Country("SA", "middle east", ("saudi arabia", "ksa"), ("riyadh", "jeddah")),
    Country("EG", "africa", ("egypt",), ("cairo",)),
    Country("ZA", "africa", ("south africa",), ("cape town", "johannesburg")),
    Country("NG", "africa", ("nigeria",), ("lagos",), ("la",)),
    Country("KE", "africa", ("kenya",), ("nairobi",)),
    Country("GH", "africa", ("ghana",), ("accra",)),
    Country(
        "IN",
        "asia pacific",
        ("india", "karnataka", "maharashtra", "telangana", "haryana", "tamil nadu"),
        (
            *("bangalore", "mumbai", "delhi", "hyderabad", "pune", "chennai"),
            *("kolkata", "ahmedabad", "jaipur", "kochi", "coimbatore", "indore"),
        ),
        ("tn", "hr"),  # Tamil Nadu, and Haryana, where Gurugram is
    ),
    Country(
        "PK",
        "asia pacific",
        ("pakistan",),
        ("karachi", "lahore", "islamabad"),
        ("sd",),  # Sindh
    ),
    Country("SG", "asia pacific", ("singapore",)),
    Country("MY", "asia pacific", ("malaysia",), ("kuala lumpur",)),
    Country("ID", "asia pacific", ("indonesia",), ("jakarta",)),
    Country("PH", "asia pacific", ("philippines",), ("manila", "makati", "cebu")),
    Country("TH", "asia pacific", ("thailand",), ("bangkok",)),
    Country("VN", "asia pacific", ("vietnam",), ("hanoi", "ho chi minh city"), ("sg",)),
    Country("JP", "asia pacific", ("japan",), ("tokyo", "osaka", "kochi")),
    Country("KR", "asia pacific", ("south korea", "korea"), ("seoul",)),
    Country("CN", "asia pacific", ("china",), ("beijing", "shanghai", "shenzhen")),
    Country("HK", "asia pacific", ("hong kong",)),
    Country("TW", "asia pacific", ("taiwan",), ("taipei",)),
    Country(
        "AU",
        "asia pacific",
        ("australia", "new south wales", "nsw", "victoria", "queensland", "qld"),
        ("sydney", "melbourne", "brisbane", "perth", "adelaide", "canberra"),
        ("wa", "sa"),
    ),
    Country("NZ", "asia pacific", ("new zealand",), ("auckland", "wellington")),
)

# Second names of the cities of ``COUNTRIES``, and places beside one of them. A
# second name of an American city goes among the names of its area in ``METROS``:
# here it would not be read.
OTHER_NAMES: Mapping[str, str] = {
    "munchen": "munich",
    "koln": "cologne",
    "dusseldorf": "cologne",
    "bonn": "cologne",
    "nurnberg": "nuremberg",
    "lisboa": "lisbon",
    "milano": "milan",
    "roma": "rome",
    "warszawa": "warsaw",
    "kiev": "kyiv",
    "wien": "vienna",
    "praha": "prague",
    "geneve": "geneva",
    "bruxelles": "brussels",
    "kobenhavn": "copenhagen",
    "den haag": "hague",
    "goteborg": "gothenburg",
    "torino": "turin",
    "frankfurt am main": "frankfurt",
    "saigon": "ho chi minh city",
    "bombay": "mumbai",
    "bengaluru": "bangalore",
    "new delhi": "delhi",
    "gurgaon": "delhi",
    "gurugram": "delhi",
    "noida": "delhi",
    "herzliya": "tel aviv",
    "raanana": "tel aviv",
    "petah tikva": "tel aviv",
    "netanya": "tel aviv",
    "kitchener": "waterloo",
    "mississauga": "toronto",
    "cdmx": "mexico city",
}

# What boards call the parts of the world, as the areas of the countries above.
AREAS: Mapping[str, tuple[str, ...]] = {
    "north america": ("north america",),
    "americas": ("north america", "latin america"),
    "amer": ("north america", "latin america"),
    "latin america": ("latin america",),
    "latam": ("latin america",),
    "south america": ("latin america",),
    "central america": ("latin america",),
    "europe": ("europe",),
    "eu": ("europe",),
    "emea": ("europe", "middle east", "africa"),
    "middle east": ("middle east",),
    "africa": ("africa",),
    "asia": ("asia pacific",),
    "asia pacific": ("asia pacific",),
    "apac": ("asia pacific",),
}


# Letters of their own to Unicode, which takes no accent off them, as a person
# with a plain keyboard types them; and signs written for an apostrophe, left out.
_PLAIN = str.maketrans(
    {"ø": "o", "ł": "l", "đ": "d", "æ": "ae", "œ": "oe"} | dict.fromkeys(".'`\u2018\u2019")
)


def folded(text: str) -> str:
    """The text as ``NAMES`` spells it: no case, accents or full stops, single spaces.

    Nor any character that is drawn as nothing.
    """
    # Each character is taken apart alone. A run of marks taken together is also put in
    # order, which takes the square of its length, and a stranger wrote a posting's place.
    apart = "".join(unicodedata.normalize("NFKD", character) for character in text.casefold())
    bare = "".join(
        character
        for character in apart
        if character not in UNSEEN and not unicodedata.combining(character)
    )
    return " ".join(bare.translate(_PLAIN).split())


def _meanings() -> dict[str, tuple[Place, ...]]:
    found: defaultdict[str, list[Place]] = defaultdict(list)
    also: defaultdict[str, list[str]] = defaultdict(list)
    for other, city in OTHER_NAMES.items():
        also[city].append(other)
    for metro in METROS:
        for state, names in metro.names.items():
            for name in names:
                found[name].append(Place(US, state, metro.name, charted=True))
    for code, name in STATES.items():
        found[code.casefold()].append(Place(US, code))
        found[name].append(Place(US, code))
        # "Washington State", said to mean neither the capital nor a city.
        found[f"{name} state"].append(Place(US, code))
    for country in COUNTRIES:
        for name in {country.code.casefold(), *country.names}:
            found[name].append(Place(country.code))
        for city in country.cities:
            for name in (city, *also[city]):
                found[name].append(Place(country.code, city=city, charted=True))
    for name, areas in AREAS.items():
        found[name].extend(Place(country.code) for country in COUNTRIES if country.area in areas)
    return {name: tuple(places) for name, places in found.items()}


NAMES: Mapping[str, tuple[Place, ...]] = _meanings()

# The codes of each country's regions that name somewhere else in ``NAMES``.
REGION_CODES: Mapping[str, frozenset[str]] = {
    country.code: frozenset(country.codes) for country in COUNTRIES
}

# Every state a metropolitan area lies in, since a posting may name any of them.
METRO_STATES: Mapping[str, frozenset[str]] = {
    metro.name: frozenset(metro.names) for metro in METROS
}
