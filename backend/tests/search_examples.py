"""Six made-up people and the invented postings their searches should and should not reach.

Every person, title and place here is invented, so this measures the rules
against what they were written for. A saved day of real postings is the better
test of what they miss.

``CITIES`` and ``COMPANIES`` are beside them: one table of cities and one of
companies as a person types them, which the search's tests and the rank's both
read, so the two cannot come to read one in two ways unseen.
"""

from dataclasses import dataclass
from typing import Any

type Posting = tuple[str, str | None]  # its title and its place


@dataclass(frozen=True)
class Example:
    """One person, and the postings inside their search, outside by title and outside by place."""

    document: dict[str, Any]
    kept: tuple[Posting, ...]
    other_titles: tuple[Posting, ...]
    other_places: tuple[Posting, ...]


def _places(*cities: str, remote: bool, states: list[str]) -> dict[str, Any]:
    return {
        "remote_ok": remote,
        "offices": [{"city": city, "days_a_week": 3} for city in cities],
        "states": states,
        "will_relocate": False,
        "relocate_for": [],
    }


OPERATIONS_COORDINATOR = Example(
    document={
        "target_titles": ["Operations Coordinator"],
        "places": _places("Chicago", remote=False, states=["IL"]),
    },
    kept=(
        ("Operations Coordinator", "Chicago, IL"),
        ("Coordinator, Operations", "Chicago"),
        ("Sales Operations Coordinator", "Hybrid - Chicago"),
        ("Senior Operations Coordinator", "Chicago, Illinois, United States"),
        ("Ops Coordinator", "New York, NY; Chicago, IL"),
        ("Operations Co-ordinator (Temporary)", "Chicago, IL"),
        ("Operations Associate", "Evanston, IL"),
        ("Associate, Clinical Operations", "Chicago, IL"),
        ("Business Operations Specialist", "Chicago or Remote"),
        ("Program Coordinator, Youth Services", "Chicago, IL"),
        ("Project Coordinator II", "Chicago, IL (HQ)"),
        ("Operations Administrator - Night Shift", None),
        ("Office Coordinator", "Oak Park, IL"),
        ("Office Coordinator", "Aurora, IL"),  # not the Aurora beside Denver
        ("Operations Coordinator, Events", "Multiple Locations"),
        ("Operations & Logistics Coordinator", "United States"),
    ),
    other_titles=(
        ("Operations Manager", "Chicago, IL"),
        ("Vice President, Operations", "Chicago, IL"),
        ("DevOps Engineer", "Chicago, IL"),
        ("Marketing Coordinator", "Chicago, IL"),
        ("Coordinated Care Nurse", "Chicago, IL"),
        ("Cooperations Specialist", "Chicago, IL"),
        ("Program Manager", "Chicago, IL"),
        ("Programming Coordinator", "Chicago, IL"),
        ("Software Engineer, Operations", "Chicago, IL"),
        ("Sales Associate", "Chicago, IL"),
        ("Warehouse Lead", "Chicago, IL"),
        ("Chief Operating Officer", "Chicago, IL"),
    ),
    other_places=(
        ("Operations Coordinator", "Austin, TX"),
        ("Operations Coordinator", "Remote"),
        ("Operations Associate", "Remote - US"),
        ("Operations Specialist", "New York, NY"),
        ("Program Coordinator", "San Francisco, CA; Austin, TX"),
        ("Project Coordinator", "London, United Kingdom"),
        ("Operations Coordinator", "Milwaukee, WI"),
        ("Operations Coordinator", "Toronto, ON"),
        ("Operations Assistant", "Dublin, Ireland"),
        ("Office Coordinator", "California"),
        ("Operations Coordinator", "Springfield, MA"),
        ("Operations Coordinator", "Hybrid - Denver"),
        ("Operations Associate", "Bengaluru, India"),
    ),
)

CLIENT_SERVICES = Example(
    document={
        "target_titles": ["Client Services Associate"],
        "title_range": {"nearby_titles": ["Patient Advocate"], "lower_level_ok": True},
        "places": _places("New York", remote=True, states=["NY", "NJ"]),
    },
    kept=(
        ("Client Services Associate", "New York, NY"),
        ("Associate Director, Client Services", "NYC"),
        ("Client Success Manager", "Remote"),
        ("Customer Success Manager, Enterprise", "Remote - US"),
        ("Manager, Customer Success", "New York, NY or Remote"),
        ("Senior Customer Success Manager", "Brooklyn, NY"),
        ("Customer Success Associate", "Jersey City, NJ"),
        ("Account Manager", "San Francisco or New York"),
        ("Technical Account Manager", "Remote, United States"),
        ("Account Coordinator", "Remote (NY, NJ, CT)"),
        ("Engagement Manager", "Remote - New Jersey"),
        ("Client Relationship Manager", "United States"),
        ("Patient Advocate", "Manhattan"),
        ("Customer Experience Manager", "Flexible"),
        ("Client Partner", "Boston, MA (Remote)"),
        ("Client Service Representative", "Hoboken, NJ"),
        ("Customer Success Lead", "Remote"),
        ("Customer Success Architect", "New York, NY"),
        ("Head of Customer Success Management", "New York, NY"),
        ("Customer Success Engineer", "New York, NY"),
        ("Customer Experience Associate", "New York, NY"),
        ("Customer Experience Specialist", "Remote"),
        ("Lead, Customer Experience", "Remote"),
        ("Customer Experience Representative", "New York, NY"),
        ("Account Management Lead", "New York, NY"),
    ),
    other_titles=(
        ("Customer Experience Designer", "New York, NY"),
        ("Accounting Manager", "New York, NY"),
        ("Account Executive", "New York, NY"),
        ("Software Engineer, Client Platform", "New York, NY"),
        ("Product Manager", "New York, NY"),
        ("Accounts Payable Clerk", "New York, NY"),
        ("Social Services Coordinator", "New York, NY"),
        ("Customer Support Representative", "New York, NY"),
        ("Customer Support Specialist", "Remote"),
        ("Patient Care Technician", "New York, NY"),
        ("Success Coach", "New York, NY"),
        ("Data Analyst", "Remote"),
        ("Services Architect", "Remote"),
    ),
    other_places=(
        ("Customer Success Manager", "London, United Kingdom"),
        ("Customer Success Manager", "Remote - UK"),
        ("Customer Success Manager", "Remote, EMEA"),
        ("Client Services Manager", "Chicago, IL"),
        ("Account Manager", "Remote (TX or CA)"),
        ("Account Manager", "Remote - Texas"),
        ("Account Coordinator", "San Francisco, CA; Austin, TX"),
        ("Client Success Manager", "Buffalo, NY"),
        ("Client Success Manager", "Sydney, Australia"),
        ("Engagement Manager", "Toronto, Canada (Remote)"),
        ("Patient Advocate", "Los Angeles, CA"),
        ("Account Manager", "Paris"),
        ("Account Manager", "Newark, DE"),
        ("Customer Success Specialist", "Hybrid - Seattle"),
    ),
)

IMPLEMENTATION_MANAGER = Example(
    document={
        "target_titles": ["Implementation Manager"],
        "places": _places(remote=True, states=["CO"]),
    },
    kept=(
        ("Implementation Manager", "Remote"),
        ("Senior Implementation Manager", "Remote - US"),
        ("Manager, Implementation", "Remote - Colorado"),
        ("Implementation Project Manager", "Remote (CO, UT, AZ)"),
        ("Product Manager, Implementation", "Remote"),
        ("Implementation Specialist", "Denver, CO or Remote"),
        ("Implementation Consultant II", "Anywhere in the US"),
        ("Software Implementation Consultant", "US-Remote"),
        ("Onboarding Manager", "United States"),
        ("Customer On-boarding Specialist", "Remote, North America"),
        ("Implementation Lead", "Austin, TX (Remote)"),
        ("Implementation Coordinator", None),
        ("Associate Implementation Manager", "Work from home"),
        ("Implementation Manager - Healthcare", "London or Remote"),
        ("Implementations Manager", "Remote"),
        ("Implementation Analyst", "Remote - US"),
        ("Customer Onboarding Lead", "US Remote"),
        ("Implementation Engineer", "Remote"),
        ("Post-Implementation Consultant", "Remote"),
        ("Onboarding Coordinator", "Remote - US"),
        ("Client Onboarding Associate", "Remote"),
    ),
    other_titles=(
        ("Systems Engineer", "Remote"),
        ("Project Manager", "Remote"),
        ("Product Manager", "Remote"),
        ("Engineering Manager", "Remote"),
        ("Customer Success Manager", "Remote"),
        ("Solutions Consultant", "Remote"),
        ("Policy Analyst", "Remote"),
        ("Deployment Strategist", "Remote"),
        ("Onboard Systems Technician", "Remote"),
        ("Operations Coordinator", "Remote"),
        ("Manager", "Remote"),
        ("Tax Consultant", "Remote"),
        ("Training Specialist", "Remote"),
    ),
    other_places=(
        ("Implementation Manager", "Denver, CO"),
        ("Implementation Manager", "New York, NY"),
        ("Implementation Specialist", "Hybrid - Chicago"),
        ("Implementation Manager", "Remote - Canada"),
        ("Implementation Manager", "Remote - California"),
        ("Implementation Consultant", "Remote - Germany"),
        ("Implementation Consultant", "London, United Kingdom"),
        ("Onboarding Manager", "Remote (NY or NJ only)"),
        ("Onboarding Manager", "San Francisco, CA; Austin, TX"),
        ("Onboarding Specialist", "Remote, LATAM"),
        ("Implementation Lead", "Mumbai, India"),
        ("Implementation Associate", "Salt Lake City, UT"),
        ("Implementation Manager", "Tokyo, Japan"),
    ),
)

BACK_END_ENGINEER = Example(
    document={
        "target_titles": ["Senior Back-End Engineer"],
        "places": _places("Boston", "San Francisco Bay Area", remote=True, states=["MA"]),
    },
    kept=(
        ("Backend Engineer", "Boston, MA"),
        ("Back End Engineer", "Cambridge, MA"),
        ("Staff Back-End Engineer", "Remote - US"),
        ("Engineer, Backend", "San Francisco, CA; Austin, TX"),
        ("Software Engineer", "Remote"),
        ("Sr. Software Engineer (Payments)", "SF"),
        ("Software Engineer II", "Palo Alto, CA"),
        ("Software Engineer, Customer Success Tools", "Boston"),
        ("Principal Software Development Engineer", "Remote - Massachusetts"),
        ("Full-Stack Engineer", "New York, NY or Remote"),
        ("Full Stack Developer", "Worcester, MA"),
        ("Front End Engineer", "Remote, USA"),
        ("Product Engineer", "Boston, Massachusetts, United States"),
        ("Python/Django Backend Developer", "Remote (US or Canada)"),
        ("Software Engineers, All Levels", "Remote - Springfield"),
        ("Rust Engineer", "Boston, MA"),
        ("Senior React Engineer", "Boston, MA"),
        ("React Developer", "Remote - US"),
        ("Node.js Developer", "Boston, MA"),
        (".NET Developer", "Boston, MA"),
        ("C++ Developer", "Boston, MA"),
        ("JavaScript Engineer", "Boston, MA"),
        ("Senior Golang Developer", "Boston, MA"),
        ("Rails Engineer", "Boston, MA"),
        ("Senior SRE, Storage", "Boston, MA"),
    ),
    other_titles=(
        ("Machine Learning Engineer", "Boston, MA"),
        ("Data Engineer", "Boston, MA"),
        ("Support Engineer", "Boston, MA"),
        ("Technical Staff Recruiter", "Boston, MA"),
        ("Engineer in Training", "Boston, MA"),
        ("Customer Success Engineer", "Boston, MA"),
        ("Sales Engineer", "Boston, MA"),
        ("Mechanical Engineer", "Boston, MA"),
        ("Production Engineer", "Boston, MA"),
        ("Rail Systems Engineer", "Boston, MA"),
        ("Go To Market Engineer", "Boston, MA"),
        ("Go-to-Market Engineer", "Boston, MA"),
        ("SAP ABAP Developer", "Boston, MA"),
        ("Controls Engineer (MATLAB)", "Boston, MA"),
        ("Software Engineering Manager", "Boston, MA"),
        ("Product Manager, Backend", "Boston, MA"),
        ("Software Account Executive", "Boston, MA"),
        ("Engineering Recruiter", "Remote"),
        ("Data Scientist", "Remote"),
        ("Product Designer", "Remote"),
        ("Business Developer", "Remote"),
        ("Operations Coordinator", "Remote"),
    ),
    other_places=(
        ("Backend Engineer", "New York, NY"),
        ("Backend Engineer", "London, United Kingdom"),
        ("Backend Engineer", "Berlin, DE"),
        ("Software Engineer", "Remote - UK"),
        ("Software Engineer", "Remote in Canada"),
        ("Software Engineer", "Remote - Washington State, Oregon"),
        ("Software Engineer", "Austin, TX"),
        ("Full-Stack Engineer", "Warsaw, Poland"),
        ("Full-Stack Engineer", "Los Angeles, CA"),
        ("Frontend Engineer", "São Paulo, Brazil"),
        ("Product Engineer", "Portland, OR and Seattle, WA"),
        ("Product Engineer", "Remote, APAC"),
        ("Software Developer", "Naperville, IL"),
    ),
)

# The same work under its other names, and two ways of naming it by the level alone.
STAFF_ENGINEER = Example(
    document={
        "target_titles": ["Staff Engineer"],
        "places": _places(remote=True, states=["MA"]),
    },
    kept=(
        ("Software Engineer", "Remote"),
        ("Senior Staff Engineer, Payments", "Remote"),
        ("Founding Engineer, Verticals", "Remote"),
        ("Engineer II", "Remote"),
        ("Lead Developer - Storefront", "Remote"),
        ("Forward Deployed Engineer", "Remote"),
        ("Site Reliability Engineer", "Remote"),
        ("Platform Engineer", "Remote"),
        ("Senior Infrastructure Engineer", "Remote"),
        ("Cloud Engineer", "Remote"),
        ("Web Engineer", "Remote"),
        ("Mobile Engineer", "Remote"),
        ("Mobile Developer", "Remote"),
        ("Senior iOS Engineer", "Remote"),
        ("iOS Developer", "Remote"),
        ("Android Engineer", "Remote"),
        ("Android Developer", "Remote"),
        ("Member of Technical Staff, Inference", "Remote"),
        ("Senior Java Engineer", "Remote"),
        ("Python Engineer", "Remote"),
        ("Go Developer", "Remote"),
        ("Ruby Developer", "Remote"),
    ),
    other_titles=(
        ("Sales Engineer", "Remote"),
        ("Security Engineer", "Remote"),
        ("Mechanical Engineer", "Remote"),
        ("Staff Accountant", "Remote"),
        ("Customer Support Engineer", "Remote"),
        ("Machine Learning Engineer", "Remote"),
        ("Data Engineer", "Remote"),
        ("Engineering Manager", "Remote"),
        ("Curriculum Developer", "Remote"),
    ),
    other_places=(("Software Engineer", "Remote - Texas"),),
)

INTERN = Example(
    document={
        "target_titles": ["Software Engineering Intern"],
        "places": _places("Boston", remote=True, states=["MA"]),
    },
    kept=(
        ("Software Engineering Intern", "Boston, MA"),
        ("Software Engineer Intern", "Boston, MA"),
        ("Software Engineer, Intern", "Remote"),
        ("Intern, Software Engineering", "Boston, MA"),
        ("Backend Engineer Intern", "Boston, MA"),
        ("Software Engineering Internship", "Boston, MA"),
        ("Software Development Intern", "Remote"),
        ("Software Developer Internship", "Boston, MA"),
        ("Web Development Internship", "Boston, MA"),
        ("SWE Intern", "Boston, MA"),
        ("Summer 2027 Software Engineering Interns", "Boston, MA"),
    ),
    other_titles=(
        ("Senior Software Engineer", "Boston, MA"),
        ("Staff Backend Engineer", "Boston, MA"),
        ("Software Engineer, Internal Tools", "Boston, MA"),
        ("Software Engineering Manager", "Boston, MA"),
        ("Director, Software Engineering", "Boston, MA"),
        ("Mechanical Engineering Intern", "Boston, MA"),
        ("Internship Program Manager", "Boston, MA"),
        ("Marketing Internship", "Boston, MA"),
    ),
    other_places=(("Software Engineer Intern", "Remote - Texas"),),
)

EXAMPLES = {
    "operations coordinator": OPERATIONS_COORDINATOR,
    "client services": CLIENT_SERVICES,
    "implementation manager": IMPLEMENTATION_MANAGER,
    "back-end engineer": BACK_END_ENGINEER,
    "staff engineer": STAFF_ENGINEER,
    "intern": INTERN,
}


@dataclass(frozen=True)
class City:
    """A city as a person typed it, and the places of postings as boards write them.

    ``near`` is in or around it: the search keeps the posting and the rank marks
    it near. ``untold`` may be, and the place does not say: the search keeps it
    for the scorer to judge and the rank does not call it near. ``elsewhere`` is
    left out of the search, and is not near.
    """

    typed: str
    near: tuple[str, ...] = ()
    untold: tuple[str, ...] = ()
    elsewhere: tuple[str, ...] = ()


CITIES = (
    City(
        "New York, NY",
        near=(
            "New York, NY",
            "New York, New York, United States",
            "New York",
            "NYC",
            "SF, NYC, Remote",
            "Brooklyn, NY",
            "Jersey City, NJ",
            "Newark, NJ",
            "Newark",
            "New York, Texas",  # a list, perhaps of two states
            "Midtown, New York, NY",
            # Words that name no place are no town before it.
            "HQ - New York",
            "Office, New York",
            "Hybrid - New York",
        ),
        untold=(
            # A source may send a country, a continent or several countries together.
            *("Multiple Locations", "USA", "Canada; USA", "Yonkers, NY", "Springfield"),
            # A town in the state far more often than a part of the city of its name.
            *("Syracuse, New York", "Ithaca, New York, USA", "Midtown, New York"),
            "Engineering - New York",  # read as a town too, though it is none
        ),
        elsewhere=(
            "Buffalo, NY",
            "New York Mills, MN",
            "Newark, DE",
            "Newark, Delaware, USA",
            "Newark, DE (Remote)",
            "Remote, New York State, USA",
            "Europe",
            "Germany",
            "France; Germany",
        ),
    ),
    City(
        "Boston, MA",
        near=(
            "Boston, Massachusetts",
            "Boston",
            "Cambridge, MA",
            "Boston Seaport, MA",
            # Lists, whose next place says nothing of which Boston this is.
            "Boston, NY, SF",
            "Boston, Remote - TX",
            "Boston, Europe",
            "Boston, NH",
        ),
        untold=("Worcester, MA", "Massachusetts", "Nashua, NH"),
        elsewhere=("Denver, CO", "Cambridge, Ontario"),
    ),
    City(
        "Boston, Massachusetts",
        near=("Boston, MA", "Boston, Massachusetts"),
        elsewhere=("New York, NY",),
    ),
    City(
        "Brooklyn, NY",
        near=("Brooklyn, NY", "New York, NY", "Brooklyn Navy Yard, NY"),
        elsewhere=("Brooklyn Park, MN",),
    ),
    City(
        "Chicago, Illinois",
        near=("Chicago, IL", "Evanston, IL", "Chicago, IN"),
        untold=("Naperville, IL", "Hammond, IN", "Kenosha, WI"),
        elsewhere=(
            *("Indianapolis, IN", "Milwaukee, WI"),
            # Cities of India, whose code is Indiana's.
            *("Kochi, IN", "Kochi, Kerala, IN", "Jaipur, IN", "Coimbatore, IN"),
            *("Indore, IN", "Ahmedabad, IN", "Kolkata, IN"),
        ),
    ),
    # Areas across a state line: the city's name is near beside either state's, and
    # a town the list lacks is untold in either.
    City(
        "Philadelphia, PA",
        near=(
            *("Philadelphia, NJ", "Philadelphia, DE", "Greater Area of Philadelphia"),
            *("King of Prussia, PA", "King of Prussia PA"),
        ),
        untold=("Camden, NJ", "Wilmington, DE", "Newark, DE"),
        elsewhere=(
            "Newark, NJ",
            # Cities of Germany, whose code is Delaware's.
            *("Düsseldorf, DE", "Dusseldorf, DE", "Bonn, DE", "Leipzig, DE", "Dresden, DE"),
            *("Nuremberg, DE", "Nürnberg, DE", "Hannover, DE"),
        ),
    ),
    City("Louisville, KY", untold=("Jeffersonville, IN",), elsewhere=("Indianapolis, IN",)),
    City("Omaha, NE", untold=("Council Bluffs, IA",), elsewhere=("Des Moines, IA",)),
    City(
        "Minneapolis, MN",
        near=("Twin Cities", "Twin Cities Metro Area, MN"),
        untold=("Hudson, WI",),
        elsewhere=("Madison, WI",),
    ),
    City("Providence, RI", untold=("Fall River, MA",), elsewhere=("Boston, MA",)),
    City(
        "Cincinnati, OH",
        near=("Cincinnati, KY",),
        untold=("Covington, KY", "Lawrenceburg, IN"),
        elsewhere=("Louisville, KY", "Indianapolis, IN"),
    ),
    City("Covington, KY", near=("Covington, KY",), untold=("Cincinnati, OH",)),
    City(
        "Memphis, TN",
        near=("Memphis, MS", "West Memphis, AR"),
        untold=("Southaven, MS",),
        # Cities of Argentina, whose code is Arkansas's.
        elsewhere=("Rosario, AR", "Mendoza, AR"),
    ),
    City(
        "Charlotte, NC",
        near=("Charlotte, SC",),
        untold=("Fort Mill, SC",),
        elsewhere=("Charleston, SC",),
    ),
    City(
        "London, UK",
        near=(
            "London, United Kingdom",
            "London, England, UK",
            "Shoreditch, London",
            "London, US-Remote",  # a list: an American London comes with its state
        ),
        untold=("United Kingdom", "Europe"),
        elsewhere=("New London, CT", "Germany", "London, ON", "London, KY, USA"),
    ),
    # The same name in two states or countries, typed and posted each way.
    City("Newark", near=("Newark, NJ", "Newark", "New York, NY"), untold=("Newark, DE",)),
    City(
        "Newark, DE",
        near=("Newark, DE", "Newark, Delaware"),
        untold=("Newark", "Wilmington, DE"),
        elsewhere=("Newark, NJ", "New York, NY", "Newark, OH", "Newark, Remote - NJ"),
    ),
    City("Denver", near=("Aurora, CO", "Aurora"), elsewhere=("Aurora, IL",)),
    City(
        "Aurora, IL",
        near=("Aurora, IL", "Aurora, Illinois"),
        untold=("Aurora", "Chicago, IL"),
        elsewhere=("Aurora, CO", "Denver, CO"),
    ),
    City("Los Angeles", near=("Glendale, CA", "Glendale"), elsewhere=("Glendale, AZ",)),
    City("Phoenix, AZ", untold=("Glendale, AZ",), elsewhere=("Glendale, CA",)),
    City(
        "London, Ontario",
        near=("London, ON", "London, Ontario, Canada"),
        untold=("London", "Toronto, ON"),
        elsewhere=("London, UK",),
    ),
    City(
        "Toronto, ON",
        near=("Toronto, Ontario, CA", "CA, Ontario, Toronto"),
        untold=("Ontario", "Ontario, CA", "Ontario, Canada"),
        elsewhere=("Ontario, CA, USA",),
    ),
    # Typed, it may be either.
    City(
        "Ontario, CA",
        near=(
            *("Ontario, CA", "Ontario", "Ontario, Canada", "Toronto, ON", "Ottawa, ON"),
            *("Kitchener, Ontario, CA", "Los Angeles, CA"),
        ),
        elsewhere=("New York, NY", "San Francisco, CA", "London, UK"),
    ),
    City("New York, NY", elsewhere=("Ontario, CA", "Ontario")),
    City("Vancouver", near=("Vancouver, BC",), untold=("Vancouver, WA",)),
    City("Vancouver, Canada", near=("Vancouver, BC",), elsewhere=("Vancouver, WA",)),
    City("Manchester, UK", near=("Manchester",), elsewhere=("Manchester, NH",)),
    # A city abroad beside its own region's code, which is a state's or a country's too.
    City(
        "Perth, Australia",
        near=("Perth, WA", "Perth, WA, Australia", "Perth, Western Australia"),
        elsewhere=("Perth, WA, USA", "Perth, Ontario", "Seattle, WA"),
    ),
    City(
        "Perth, WA",
        near=("Perth, WA", "Perth, Australia", "Perth", "Perth, WA, USA"),
        untold=("Seattle, WA",),
        elsewhere=("Sydney, Australia", "Perth, Ontario"),
    ),
    City("Perth, WA, Australia", near=("Perth, WA",), elsewhere=("Perth, WA, USA",)),
    City(
        "Milan, MI, USA",
        near=("Milan, MI", "Milan, MI, USA"),
        untold=("Milan", "Detroit, MI"),
        elsewhere=("Milan, Italy", "Milan, MI, Italy"),
    ),
    City("Chennai, TN", near=("Chennai, India",), elsewhere=("Mumbai, India",)),
    City("Nashville, TN", untold=("Chennai, TN",), elsewhere=("Chennai, TN, India",)),
    City("Monterrey, NL", near=("Monterrey, Mexico",), elsewhere=("Amsterdam, NL",)),
    City(
        "Washington, DC",
        near=("Capitol Hill, Washington, DC", "Georgetown, DC"),
        untold=("Bogotá, D.C.", "Olympia, Washington", "Tacoma, Washington, United States"),
        elsewhere=("Bogotá, D.C., Colombia",),
    ),
    City(
        "Los Angeles, CA",
        near=(
            *("Venice Beach, LA, CA", "West LA", "East LA", "South LA"),
            # A city of its area with the name of a province of Canada, whose code is CA.
            *("Ontario, CA", "Ontario CA", "CA - Ontario", "Ontario, CA 91761"),
            "Ontario, CA, USA",
        ),
        untold=("Baton Rouge, LA", "Hollywood, LA"),
        elsewhere=(
            *("Lagos, LA", "Lagos, LA, Nigeria"),
            *("Ontario", "Toronto, Ontario, CA", "CA, Ontario, Toronto", "London, Ontario"),
        ),
    ),
    City(
        "New York", near=("New York, NY",), untold=("Syracuse, New York", "Ithaca, New York, USA")
    ),
    City(
        "Albany, New York",
        near=("Albany, NY", "Albany, New York"),
        untold=("New York, NY", "Yonkers, NY"),
    ),
    City("Seattle, Washington", near=("Seattle, WA",), elsewhere=("Washington, DC",)),
    City("Berlin", near=("Berlin, Germany",), untold=("Germany", "Europe", "France; Germany")),
    City(
        "Washington",
        # The area is in three states, so a town of one beside another is still in it.
        near=("Washington, DC", "Washington, D.C.", "Arlington, VA", "Bethesda, VA"),
        elsewhere=("Seattle, Washington", "Remote - Washington State"),
    ),
    City("West LA", near=("Los Angeles, CA", "Santa Monica, CA"), elsewhere=("New Orleans, LA",)),
    City("SF", near=("San Francisco, CA", "Palo Alto, CA"), elsewhere=("Seattle, WA",)),
    City("San Jose, CA", near=("San Jose", "SF, TX"), elsewhere=("San Jose, Costa Rica",)),
    City("Montreal", near=("Montréal, QC",), elsewhere=("Toronto, ON",)),
    City(
        "St. Louis",
        near=("Saint Louis, MO", "St. Louis, MO", "St. Louis, IL"),
        untold=("Belleville, IL",),
        elsewhere=(
            *("Austin, TX", "Chicago, IL"),
            # Cities of Israel, whose code is Illinois's.
            *("Herzliya, IL", "Ra'anana, IL", "Raanana, IL", "Petah Tikva, IL", "Netanya, IL"),
        ),
    ),
    City(
        "Tel Aviv",
        # Towns of its area, which the list reads as the city itself.
        near=(
            *("Tel Aviv, Israel", "Herzliya, Israel", "Herzliya, IL", "Ra'anana, Israel"),
            *("Petah Tikva", "Netanya, Israel", "Herzliya, Tel Aviv District, Israel"),
        ),
        untold=("Rehovot, Israel", "Israel"),
        elsewhere=("Haifa, Israel", "Chicago, IL"),
    ),
    City("Herzliya", near=("Tel Aviv, Israel", "Ra'anana, Israel"), elsewhere=("Jerusalem",)),
    City(
        "Cologne",  # with the two cities beside it
        near=("Köln, DE", "Düsseldorf, Germany", "Dusseldorf, DE", "Bonn, Germany"),
        untold=("Leverkusen, Germany", "Germany"),
        elsewhere=("Leipzig, Germany", "Frankfurt, Germany"),
    ),
    # Cities by their own names, and by the ones they had.
    City("Wien", near=("Vienna, Austria",), elsewhere=("Berlin, Germany",)),
    City("Praha", near=("Prague, Czech Republic",), elsewhere=("Brno, Czechia",)),
    City("Genève", near=("Geneva, Switzerland",), elsewhere=("Zürich, CH",)),
    City("Bruxelles", near=("Brussels, Belgium",), elsewhere=("Antwerp, Belgium",)),
    City("København", near=("Copenhagen, Denmark", "Kobenhavn"), elsewhere=("Aarhus, Denmark",)),
    City("Den Haag", near=("The Hague, Netherlands",), elsewhere=("Amsterdam",)),
    City("Göteborg", near=("Gothenburg, Sweden",), elsewhere=("Stockholm, Sweden",)),
    City("Torino", near=("Turin, Italy",), elsewhere=("Milano, Italy",)),
    City("Frankfurt am Main", near=("Frankfurt, Germany",), elsewhere=("Berlin, Germany",)),
    City("Saigon", near=("Ho Chi Minh City, Vietnam",), elsewhere=("Hanoi, Vietnam",)),
    City("Bombay", near=("Mumbai, India",), elsewhere=("Delhi, India",)),
    City("Vienna, Austria", near=("Wien",), elsewhere=("Vienna, VA",)),
    City("Düsseldorf", near=("Cologne, Germany", "Düsseldorf"), elsewhere=("Berlin, Germany",)),
    City(
        "Leipzig, Germany",
        near=("Leipzig", "Leipzig, DE"),
        untold=("Halle, Germany",),
        elsewhere=("Dresden, Germany",),
    ),
    City(
        "Rosario, Argentina",
        near=("Rosario", "Rosario, AR"),
        elsewhere=("Mendoza, Argentina", "Buenos Aires, Argentina"),
    ),
    # A city of India and one of Japan.
    City("Kochi", near=("Kochi, India", "Kochi, Japan"), elsewhere=("Tokyo, Japan",)),
    City("Kochi, Japan", near=("Kochi",), elsewhere=("Kochi, India", "Kochi, IN")),
    City("Kochi, India", near=("Kochi", "Kochi, IN"), elsewhere=("Kochi, Japan",)),
    City("Kansas City, KS", near=("Kansas City, MO", "Kansas City, KS", "Kansas City")),
    City("Kansas City, MO", near=("Kansas City, MO", "Kansas City, KS", "Kansas City")),
    City(
        "NY",  # a state's two letters typed as a city
        near=("New York, NY",),
        elsewhere=("Boston, MA",),
    ),
    City("Reading, UK", near=("Reading, United Kingdom",), elsewhere=("Reading, PA",)),
    City(
        "Asheville, NC",  # a town the list of names lacks
        near=("Asheville, NC", "Asheville", "Asheville, North Carolina"),
        untold=("Black Mountain, NC",),
        elsewhere=("Asheville, OH", "Boston, MA"),
    ),
    City("Winston-Salem", near=("Winston-Salem, NC", "Winston-Salem"), untold=("Salem, OR",)),
    City("Portland", near=("Portland, OR", "Portland, ME", "Portland")),
    City(
        "Portland, OR",
        near=("Portland Campus", "Portland", "Portland, WA"),
        untold=("Vancouver, WA",),
        elsewhere=("Portland, ME", "Vancouver, BC", "Seattle, WA"),
    ),
    City(
        "Vancouver, WA",
        near=("Vancouver, WA",),
        untold=("Vancouver", "Portland, OR", "Seattle, WA"),
        elsewhere=("Vancouver, BC", "Portland, ME"),
    ),
)

# A company as a person listed it to move for, a posting's company or the name of
# its board, which stands in for one its source does not name, and whether they
# are the same.
COMPANIES = (
    ("Acme Robotics", "Acme Robotics", True),
    ("acme robotics", "Acme Robotics", True),
    ("Acme Robotics", "Acme Robotics, Inc.", True),
    ("Acme Robotics Corporation", "Acme Robotics", True),
    ("Acme", "Acme Robotics", True),
    ("Acme Robotics", "acmerobotics", True),
    ("Acme Robotics, Inc.", "acmerobotics", True),
    ("Acme Robotics", "acme-robotics", True),
    ("acmerobotics", "Acme Robotics", True),
    ("Example-Board", "example-board", True),
    # Part of a name run together is no company, and no break says where it ends.
    ("Acme", "acmerobotics", False),
    ("Acme Robotics", "Acme", False),
    ("Acme Robotics", "Other Co", False),
    ("***", "&&&", False),
)
