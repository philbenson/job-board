"""What drops a posting by its title: the person's own words, its level, its languages."""

import time
from pathlib import Path
from typing import Any, get_args

import pytest

from job_board.job_search.search import search_for
from job_board.postings.head import PostingHead
from job_board.profiles.profile import Profile
from job_board.table_codes import DropKind
from job_board.title_filters.checks import Drop, Seeker
from job_board.title_filters.search_and_checks import drops_among

KINDS: dict[str, DropKind] = {kind: kind for kind in get_args(DropKind.__value__)}
INVENTED_TITLES = Path(__file__).with_name("invented_titles.txt")


def seeker(
    *own_words: str,
    titles: tuple[str, ...] = ("Staff Engineer",),
    nearby: tuple[str, ...] | None = None,
    lower_level_ok: bool = False,
    skills: tuple[str, ...] | None = None,
) -> Seeker:
    document: dict[str, Any] = {"target_titles": list(titles)}
    if nearby is not None or lower_level_ok:
        document["title_range"] = {
            "nearby_titles": list(nearby or ()),
            "lower_level_ok": lower_level_ok,
        }
    if skills is not None:
        document["skills"] = {"skills": [{"name": name, "years": 3} for name in skills]}
    return Seeker(Profile.model_validate(document), own_words)


PEOPLE = {
    "ada": seeker(
        *("sales", "unity", "source", "customer", "manager", "product", "designer"),
        "machine learning",
        titles=("Staff Engineer", "Senior Software Engineer", "Backend Engineer"),
        nearby=("Product Engineer",),
        skills=("Python", "Go", "PostgreSQL"),
    ),
    "ben": seeker(
        *("data", "staff", "embedded", "qa", "lead"),
        titles=("Frontend Engineer", "Software Engineer"),
        nearby=(),
        lower_level_ok=True,
        skills=("TypeScript", "React"),
    ),
    "cleo": seeker(
        titles=("Software Engineering Intern",),
        nearby=("Junior Developer",),
        skills=("C", "Spreadsheets"),
    ),
    "dev": seeker(titles=("Software Engineering Intern",), nearby=()),
    "eli": seeker(titles=("New Grad Software Engineer",), nearby=()),
}


def drop(person: Seeker, title: str) -> Drop | None:
    return drops_among(person, [PostingHead(1, title, "Example Co", "Remote", None)]).get(1)


def invented_day() -> list[tuple[str, dict[str, Drop]]]:
    day = []
    for line in INVENTED_TITLES.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        title, *verdicts = line.split(" | ")
        expected = {}
        for verdict in verdicts:
            name, rule = verdict.split(": ", 1)
            kind, word = rule.split(" ", 1)
            expected[name] = Drop(KINDS[kind], word)
        assert expected.keys() <= PEOPLE.keys()
        day.append((title, expected))
    return day


@pytest.mark.parametrize(
    ("own_word", "title"),
    [
        ("senior", "Sr. Backend Engineer"),
        ("sr", "Senior Backend Engineer"),
        ("backend engineer", "Backend Engineers"),
        ("backend engineers", "Back-End Engineer"),
        ("front end", "Front-End Developer"),
        ("operations manager", "Ops Mgr"),
        *(("contract", "Contract Recruiter"), ("contracts", "Contracts Manager")),
        ("entry-level", "Entry Level Technician"),
    ],
)
def test_a_word_of_their_own_drops_its_other_spellings(own_word: str, title: str) -> None:
    assert drop(seeker(own_word, lower_level_ok=True), title) == Drop("word", own_word)


@pytest.mark.parametrize(
    ("own_word", "title"),
    [
        ("sales", "SDR"),
        ("president", "VP of Engineering"),
        ("human", "HR Partner"),
        ("engineer", "Engineering Manager"),
        ("new", "News Editor"),
        # Temporary work is ruled out, and work on contracts is not.
        *(("contract", "Contracts Manager"), ("contract", "Commercial Contracts Counsel")),
        ("security", "Securities Analyst"),
        ("account", "Accounts Payable Clerk"),
        ("golang", "Grab and Go Attendant"),
        ("intern", "Internship Coordinator"),
        ("implementation", "Post-Implementation Consultant"),
        ("end", "Backend Developer"),
    ],
)
def test_a_word_of_their_own_drops_no_other_word(own_word: str, title: str) -> None:
    assert drop(seeker(own_word, lower_level_ok=True), title) is None


def test_the_invented_day_of_titles_is_judged_as_marked() -> None:
    day = invented_day()
    assert len(day) >= 150

    # Every mismatch at once, so a change to the rules shows all it moved.
    wrong = [
        f"{title!r} for {name}: marked {expected.get(name)}, judged {judged}"
        for title, expected in day
        for name, person in PEOPLE.items()
        if (judged := drop(person, title)) != expected.get(name)
    ]
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize(
    ("start", "repeated"),
    [
        ("Recruiter, Hiring ", "Interns "),
        ("Recruiter, Hiring ", "Jr. "),
        ("Nurse, ", "MLK Jr. "),
        ("Junior Engineer ", "or "),
        ("Junior ", "Engineer / "),
        ("Senior / ", "Engineer / Junior "),
        ("", "Senior x / Junior x "),
        ("", "Senior Engineer / Junior Engineer x / "),
    ],
)
def test_a_title_eight_times_as_long_takes_no_square_of_that(start: str, repeated: str) -> None:
    # A board may send one of any length, and a title is judged while others wait.
    person = seeker(nearby=())

    def takes(length: int) -> float:
        title = start + repeated * (length // len(repeated))
        times: list[float] = []
        for _ in range(3):
            began = time.thread_time()  # of this thread alone, so a busy machine adds little
            drop(person, title)
            times.append(time.thread_time() - began)
        return min(times)

    assert takes(24_000) < 30 * takes(3_000)  # its square would be 64


@pytest.mark.parametrize(
    "title",
    [
        "Junior Engineer",
        "Junior Engineer / Senior Engineer",
        "Recruiter, Hiring Interns",
        "Nurse, MLK Jr. Hospital",
        "Data Scientist, Internship",
    ],
)
def test_a_title_is_judged_as_before_whatever_is_written_after_it(title: str) -> None:
    person = seeker(nearby=())

    assert drop(person, title + ", our own team" * 2_000) == drop(person, title)


def test_a_person_with_nothing_but_a_title_loses_only_training() -> None:
    plain = seeker()

    assert drop(plain, "Sales Manager, Java") is None
    assert drop(plain, "Engineering Intern") == Drop("level", "intern")


def test_junior_waits_until_the_person_says_how_far_they_will_look() -> None:
    assert drop(seeker(), "Junior Engineer") is None
    assert drop(seeker(), "Engineer, New Grad") is None
    assert drop(seeker(nearby=()), "Junior Engineer") == Drop("level", "junior")


@pytest.mark.parametrize("wanted", ["Engineering Intern", "Apprentice Engineer"])
def test_wanting_training_keeps_every_level(wanted: str) -> None:
    for person in (seeker(titles=(wanted,), nearby=()), seeker(nearby=(wanted,))):
        assert drop(person, "Engineering Trainee") is None
        assert drop(person, "Junior Engineer") is None
        assert drop(person, "Engineer, New Grad") is None


@pytest.mark.parametrize("wanted", ["Jr. Developer", "Entry-Level Developer", "New Grad Developer"])
def test_wanting_a_junior_role_keeps_that_level_and_not_training(wanted: str) -> None:
    for person in (seeker(titles=(wanted,), nearby=()), seeker(nearby=(wanted,))):
        assert drop(person, "Junior Engineer") is None
        assert drop(person, "Engineer, New Graduate") is None
        assert drop(person, "Engineering Trainee") == Drop("level", "trainee")


def test_a_level_down_being_fine_lets_in_junior_and_not_an_internship() -> None:
    flexible = seeker(lower_level_ok=True)

    assert drop(flexible, "Junior Engineer") is None
    assert drop(flexible, "Entry-Level Engineer") is None
    assert drop(flexible, "Engineer, New Grad") is None
    assert drop(flexible, "Engineering Intern") == Drop("level", "intern")


@pytest.mark.parametrize(
    "title",
    [
        "Internship Coordinator",
        "Internship Program Coordinator",
        "Manager, Apprenticeship Programmes Lead",
        "Traineeships Administrator",
        "Manager, Internship Programs",
        "Program Manager, Internships",
        "Engineering Manager, Intern Program",
        "Remote - Program Manager, Internships",
        "People Team - Manager, Internship Programs",
        "Program Mgr, Internships",
        "Director of Apprenticeships",
        "Head of Internships",
        "Remote - Head of Internships",
        "Internship Programs - Program Manager",
        "Intern Program - Program Manager, Americas",
        "Apprenticeships - Head of Delivery",
        "Apprenticeship Programme - Head of Delivery",
        "Internship Program - Head of Operations",
        "Internships - Head of Programs",
        "Junior High Math Teacher",
        "Junior Varsity Coach",
    ],
)
def test_a_level_word_that_names_a_programme_or_a_school_drops_nothing(title: str) -> None:
    assert drop(seeker(nearby=()), title) is None


@pytest.mark.parametrize(
    "title",
    [
        "University Recruiting Manager, New Grads",
        "Recruiting Manager (New Grad Hiring)",
        "Senior Manager, New Grad Recruiting",
        "Campus - Recruiting Coordinator, New Grads",
        "Manager, Intern Recruiting",
        "Manager, Intern and New Grad Recruiting",
        "Senior Manager, Intern & New Grad Recruiting",
        "Program Manager - New Grad & Intern Recruiting",
        "Intern Recruiting Coordinator",
        "Trainee Recruiting Lead",
    ],
)
def test_whom_a_recruiting_job_hires_is_not_its_level(title: str) -> None:
    person = seeker(titles=("Senior Recruiter", "Recruiting Manager"), nearby=())

    assert drop(person, title) is None


@pytest.mark.parametrize(
    ("title", "word"),
    [
        ("Intern, Program Manager", "intern"),  # an intern's job, and "Intern Program Manager" too
        ("Marketing Intern - Program Manager, Internships", "intern"),
        ("Program Manager, Internships (Intern)", "intern"),
        ("Manager Trainee Program", "trainee"),
        ("Head of Marketing (Internship)", "internship"),
        ("Internship Program, Engineering", "internship"),
        ("Internship Coordinator Intern", "intern"),
        ("Internship Coordinator, Summer Internship", "internship"),
        ("Marketing Manager, Internship", "internship"),
        ("Program Intern, Internship Program", "intern"),
        ("Internship Program - Marketing Specialist", "internship"),
        ("Remote, Internship Program - Marketing Specialist", "internship"),
        ("Internship Program - Product Manager", "internship"),
        ("Internship Program Head", "internship"),
        ("Internship Program - Head Office", "internship"),
        ("Apprenticeship - Head Chef", "apprenticeship"),
        ("Apprentice Programme - Operations Manager, UK", "apprentice"),
        ("Account Manager Trainee Program - Manager", "trainee"),
        ("Engineer, Internship Program", "internship"),
        ("Manager, Internship Programs (Internship)", "internship"),
        ("Recruiting Intern", "intern"),
        ("Intern, Recruiting", "intern"),
        ("Trainee Recruiting Consultant", "trainee"),
        ("Recruiting - Summer Intern", "intern"),
        ("Recruiting Manager (Entry Level)", "entry level"),
        ("People Team, Junior Recruiting Coordinator", "junior"),
        ("Software Engineer (New Grad) - Recruiting Platform", "new grad"),
        ("Software Engineer - New Grad, Recruiting Platform", "new grad"),
        ("Junior High School Liaison, Junior Grade", "junior"),
    ],
)
def test_a_level_word_still_drops_where_it_is_the_level(title: str, word: str) -> None:
    assert drop(seeker(nearby=()), title) == Drop("level", word)


@pytest.mark.parametrize(
    "title",
    [
        "Junior/Senior Software Engineer",
        "Jr/Sr Software Engineer",
        "Sr. or Jr. Software Engineer",
        "Software Engineer (Junior, Mid or Senior)",
        "Software Engineer (Junior, Mid-Level, and Staff)",
        "Entry Level to Senior Software Engineer",
        "Junior to Principal Engineer",
        "Junior & Senior Software Engineers",
        "Junior through Senior Software Engineer",
        "Junior thru Senior Software Engineer",
        "Software Engineer (Junior - Senior)",
        "Software Engineer (Junior- Senior)",
        "Software Engineer (Junior\u2013Senior)",
        "Software Engineer, Senior \u2014 Junior",
        "Jr.-Sr. Software Engineer",
        "Junior + Senior Software Engineers",
        "Junior+ Software Engineer",
        "Entry-Level+ Software Engineer",
        "Junior/Senior Housing Officer",
        "Junior & Senior Care Assistants",
    ],
)
def test_a_title_open_from_junior_up_to_a_higher_level_is_kept(title: str) -> None:
    assert drop(seeker(nearby=()), title) is None


@pytest.mark.parametrize(
    "title",
    [
        "Junior Engineer / Senior Engineer",
        "Senior Engineer / Junior Engineer",
        "Junior Software Engineer or Senior Software Engineer",
        "Senior Software Engineer, Junior Software Engineer",
        "Jr. Engineer and Sr. Engineer (Remote)",
        "Platform Team: Entry-Level Engineer to Staff Engineer",
        "New Grad Engineer / Senior Engineer, Payments",
    ],
)
def test_a_title_that_names_one_job_at_two_levels_is_kept(title: str) -> None:
    assert drop(seeker(nearby=()), title) is None


@pytest.mark.parametrize(
    "title",
    [
        "Junior Staff Accountant",
        "Junior or Mid Engineer",
        # The words after the two levels differ, or nothing joins the two.
        "Junior Engineer, Senior Living",
        "Junior Designer, Senior Living",
        "Junior Accountant, Lead Generation",
        "Junior Engineer / Senior Designer",
        "Junior Software Engineer / Senior Engineer",
        "Junior Engineer Senior Engineer",
        # A higher word that names a field, after a comma or a dash.
        "Caregiver, Junior, Senior Living",
        "Junior \u2013 Lead Generation Specialist",
        "Caregiver (Junior) - Senior Care",
        "Junior C++ Engineer",
        "Junior Engineer + Bonus",
        "Junior - Mid Engineer",
        "Junior Engineer / Mid-Level Engineer",
        "Junior Engineer, Platform / Senior Engineer",
    ],
)
def test_a_higher_word_not_joined_to_junior_changes_nothing(title: str) -> None:
    assert drop(seeker(nearby=()), title) == Drop("level", "junior")


@pytest.mark.parametrize(
    ("wanted", "title"),
    [
        ("Senior Product Engineer", "Sr. Product Engineer"),
        ("Sr Product Engineer", "Senior Product Engineer"),
        ("Junior Product Engineer", "Jr. Product Engineer"),
        ("Jr Product Engineer", "Junior Product Engineer, Payments"),
    ],
)
def test_their_title_is_found_however_its_level_is_shortened(wanted: str, title: str) -> None:
    person = seeker("product", titles=(wanted,), lower_level_ok=True)
    assert drop(person, title) is None
    assert drop(person, "Product Engineer") == Drop("word", "product")


def test_their_words_pass_over_a_team_named_after_a_bar() -> None:
    assert drop(seeker("sales"), "Platform Engineer | Sales Tools") is None
    assert drop(seeker("sales"), "Sales Engineer | Platform") == Drop("word", "sales")


def test_their_words_pass_over_a_team_or_a_place_named_first() -> None:
    assert drop(seeker("sales"), "Sales - Data Analyst") is None
    assert drop(seeker("remote"), "Remote: Data Analyst, Sales") is None
    assert drop(seeker("sales"), "Remote - Sales Engineer") == Drop("word", "sales")
    # Where no part ends with a role the code knows, the first is read.
    assert drop(seeker("barista"), "Barista - Marketing Floor") == Drop("word", "barista")
    assert drop(seeker("marketing"), "Barista - Marketing Floor") is None
    # A remark in brackets is passed over even when it names a role.
    assert drop(seeker("sales"), "[Partner] Sales Engineer") == Drop("word", "sales")


@pytest.mark.parametrize(
    ("own_word", "wanted", "title", "dropped"),
    [
        ("senior", "Backend Developer", "Senior - Software Engineer", True),
        ("senior", "Backend Developer", "Senior | Backend Engineer", True),
        ("senior", "Backend Developer", "Sr. - Software Engineer", True),
        ("principal", "Backend Developer", "Principal: Software Engineer", True),
        ("staff", "Backend Developer", "Staff - Software Engineer", True),
        ("associate", "Backend Developer", "Associate - Software Engineer", True),
        ("entry level", "Backend Developer", "Entry Level - Software Engineer", True),
        ("contract", "Backend Developer", "Contract - Software Engineer", True),
        ("contract", "Backend Developer", "Contract: Senior Software Engineer (6 months)", True),
        ("temporary", "Backend Developer", "Temporary - Software Engineer", True),
        ("part-time", "Backend Developer", "Part-Time - Software Engineer", True),
        ("part time", "Backend Developer", "Part Time - Software Engineer", True),
        ("freelance", "Backend Developer", "Freelance | Software Engineer", True),
        ("volunteer", "Backend Developer", "Volunteer: Software Engineer", True),
        ("interim", "Backend Developer", "Interim, Senior - Software Engineer", True),
        ("contract", "Backend Developer", "Senior Contract - Software Engineer", True),
        # Each such part, wherever it stands before the role.
        ("senior", "Backend Developer", "Remote - Senior - Software Engineer", True),
        ("contract", "Backend Developer", "Remote - Contract - Software Engineer", True),
        ("contract", "Backend Developer", "Senior, Contract - Software Engineer", True),
        ("senior", "Backend Developer", "Senior, Contract - Software Engineer", True),
        ("senior", "Backend Developer", "Contract, Senior - Software Engineer", True),
        ("senior", "Backend Developer", "Interim, Senior - Software Engineer", True),
        ("contract", "Backend Developer", "[Contract] Software Engineer", True),
        # The role's own part is read as well, and the two as one text.
        ("software", "Backend Developer", "Contract - Software Engineer", True),
        ("senior software engineer", "Backend Developer", "Senior - Software Engineer", True),
        # A team, a place or a remark first, which says neither.
        ("sales", "Backend Developer", "Sales - Senior Software Engineer", False),
        ("remote", "Backend Developer", "Remote - Senior Software Engineer", False),
        ("icu", "Medical Assistant", "ICU - Nurse", False),
        ("contracts", "Backend Developer", "Contracts - Senior Counsel", False),
        ("staff", "Backend Developer", "Staff Augmentation - Software Engineer", False),
        ("w2", "Backend Developer", "W2 - Software Engineer", False),
        ("remote", "Backend Developer", "Remote - Senior - Software Engineer", False),
        # A level or a kind of engagement with more said beside it, or after the role.
        ("contract", "Backend Developer", "6 Month Contract - Software Engineer", False),
        ("contract", "Backend Developer", "Remote - Software Engineer - Contract", False),
        # What they want is kept, wherever the title puts its level.
        ("lead", "Nurse", "Lead - Nurse", False),
        ("senior", "Software Engineer", "Senior - Software Engineer", False),
    ],
)
def test_their_words_read_a_level_or_a_kind_of_engagement_named_before_the_role(
    own_word: str, wanted: str, title: str, dropped: bool
) -> None:
    judged = drop(seeker(own_word, titles=(wanted,), lower_level_ok=True), title)

    assert judged == (Drop("word", own_word) if dropped else None)


def test_their_title_in_the_role_part_is_never_dropped_by_their_words_alone() -> None:
    person = seeker("sales", titles=("Platform Lead",), nearby=(), skills=("Python",))

    assert drop(person, "Sales Platform Lead") is None
    assert drop(person, "Sales Associate, Platform Lead") == Drop("word", "sales")
    assert drop(person, "Junior Sales Platform Lead") == Drop("level", "junior")
    assert drop(person, "Sales Platform Lead, Java") == Drop("language", "Java")


@pytest.mark.parametrize(
    ("own_word", "wanted", "title"),
    [
        ("sales", "Sales Engineer / Solutions Engineer", "Sales Engineer"),
        ("sales", "Sales Engineer / Solutions Engineer", "Enterprise Sales Engineer"),
        ("account", "Account Executive (B2B SaaS)", "Account Executive"),
        ("staff", "Frontend Engineer", "Staff Front-End Engineer"),
        ("staff", "Frontend Engineer", "Staff Front End Engineer"),
        ("staff", "Frontend Engineer", "Staff Frontend Engineers"),
        ("regional", "Operations Manager", "Regional Ops Manager"),
        ("regional", "Operations Manager", "Regional Operations Mgr"),
        ("litigation", "Paralegal/Legal Assistant", "Litigation Paralegal II"),
        ("ai", "AI/ML Engineer", "AI Engineer"),
        # The team or the place first, with a role that is listed and with one that is not.
        ("sales", "Senior Software Engineer", "Sales - Senior Software Engineer"),
        ("remote", "Paralegal", "Remote - Paralegal"),
        ("litigation", "Paralegal", "Litigation: Paralegal"),
        ("icu", "Nurse", "ICU - Nurse"),
        ("platform", "Staff Engineer", "Platform | Staff Engineer"),
        ("data", "Software Engineer", "Data: Software Engineer"),
        ("marketing", "Data Analyst", "Marketing - Data Analyst"),
        ("paralegal", "Paralegal", "Remote - Paralegal"),
        ("senior", "Senior Software Engineer", "Sales - Senior Software Engineer"),
        ("software", "Software Engineer - Payments", "Payments - Software Engineer"),
        ("software", "Payments - Software Engineer", "Software Engineer, Payments"),
    ],
)
def test_their_words_never_drop_a_title_the_search_reads_as_wanted(
    own_word: str, wanted: str, title: str
) -> None:
    person = seeker(own_word, titles=(wanted,))

    assert search_for(person.profile).outside(title, None, None, None) is None
    assert drop(person, title) is None


@pytest.mark.parametrize(
    ("own_word", "wanted", "title"),
    [
        ("sales", "Sales Engineer / Solutions Engineer", "Sales Development Engineer"),
        ("staff", "Frontend Engineer", "Staff Software Engineer"),
        ("ai", "AI/ML Engineer", "AI Account Executive"),
        ("ai", "AI/ML Engineer", "AI Research Scientist"),
        ("associate", "Sales/Marketing Manager", "Sales Associate"),
        ("account", "Operations Manager", "Account Manager, Operations"),
    ],
)
def test_a_title_that_only_resembles_a_wanted_one_is_still_dropped(
    own_word: str, wanted: str, title: str
) -> None:
    assert drop(seeker(own_word, titles=(wanted,)), title) == Drop("word", own_word)


def test_a_remark_that_names_a_level_still_asks_for_it() -> None:
    person = seeker(titles=("Software Engineer (New Grad)",), nearby=())

    assert drop(person, "Junior Software Engineer") is None


WITH_A_TEAM_OR_A_PLACE = (
    "Account Executive, Sales",
    "Partner Manager - EMEA",
    "Senior Sales Lead (Remote)",
    "Manager, Customer Success",
    "VP, Engineering",
)


@pytest.mark.parametrize("wanted", WITH_A_TEAM_OR_A_PLACE)
def test_a_posting_whose_whole_title_they_added_is_let_back(wanted: str) -> None:
    person = seeker("account", "partner", "sales", "manager", "vp", nearby=(wanted,))

    assert drop(person, wanted) is None


@pytest.mark.parametrize(
    "title",
    [
        "Account Executive, EMEA",
        "Partner Manager - APAC",
        "Manager, Client Services",
        "Account Manager",
        "VP, Sales",
    ],
)
def test_a_title_added_with_a_team_or_a_place_still_needs_them(title: str) -> None:
    person = seeker(
        *("account", "partner", "sales", "manager", "vp"), nearby=WITH_A_TEAM_OR_A_PLACE
    )

    assert drop(person, title) is not None


def test_a_remark_typed_beside_a_title_is_needed_only_by_a_role_of_one_word() -> None:
    person = seeker("sales", nearby=("Senior Sales Lead (Remote)", "Engineer (Backend)"))

    assert drop(person, "Senior Sales Lead") is None

    assert drop(person, "Backend Sales Engineer") is None
    assert drop(person, "Sales Engineer") == Drop("word", "sales")


@pytest.mark.parametrize("skills", [None, (), ("React", "PostgreSQL", "C", "Go to market")])
def test_languages_wait_for_skills_that_name_one(skills: tuple[str, ...] | None) -> None:
    assert drop(seeker(skills=skills), "Java Engineer") is None


@pytest.mark.parametrize(
    ("skill", "title"),
    [
        ("React", "Frontend Engineer, TypeScript"),
        ("React.js", "Software Engineer (JavaScript)"),
        ("AngularJS", "JavaScript Developer"),
        ("Angular", "JavaScript Developer"),
        ("Vue.js", "Node.js Engineer"),
        ("Vue", "JavaScript Developer"),
        ("Next.js", "TypeScript Engineer"),
        ("Django", "Python Engineer"),
        ("Flask", "Python Engineer"),
        ("Rails", "Ruby Engineer"),
        ("Spring Boot", "Java Developer"),
        ("Laravel", "PHP Developer"),
    ],
)
def test_whoever_knows_a_framework_knows_its_language(skill: str, title: str) -> None:
    assert drop(seeker(skills=(skill, "Rust")), title) is None
    assert drop(seeker(skills=("Rust",)), title) is not None
    # The framework alone says nothing of the languages they lack.
    assert drop(seeker(skills=(skill,)), "Scala Engineer") is None


@pytest.mark.parametrize(
    ("skill", "title"),
    [
        ("JavaScript", "TypeScript Engineer"),
        ("TypeScript", "JavaScript Engineer"),
        ("Node.js", "JavaScript Engineer"),
        (".NET", "C# Engineer"),
        ("Golang", "Go Engineer"),
        ("Python 3 / Django", "Python Engineer"),
        ("Kotlin", "Java/Kotlin Engineer"),
    ],
)
def test_a_language_known_under_another_name_is_known(skill: str, title: str) -> None:
    assert drop(seeker(skills=(skill,)), title) is None


@pytest.mark.parametrize(
    ("skills", "title"),
    [
        (("C", "Python"), "C/C++ Developer"),
        (("R", "SQL", "Java"), "Data Analyst (SQL, Python)"),
        (("R", "SQL", "Java"), "Data Scientist (R/Python)"),
        (("Node", "Python"), "Node.js Engineer"),
        (("Node", "Python"), "Senior Software Engineer (TypeScript, Node)"),
        (("Rails", "Python"), "Ruby on Rails Engineer"),
        (("Objective C", "Python"), "iOS Engineer (Objective-C)"),
        (("Machine learning", "Python"), "Machine Learning Engineer, Scala"),
        (("Golang",), "Python and Go Engineer"),
        (("Python and Go",), "Go Engineer"),
    ],
)
def test_a_title_that_names_a_skill_of_theirs_is_kept(skills: tuple[str, ...], title: str) -> None:
    assert drop(seeker(skills=skills), title) is None


def test_a_skill_is_read_as_whole_words() -> None:
    person = seeker(skills=("Rail", "Python"))

    assert drop(person, "Ruby on Rails Engineer") == Drop("language", "Ruby")


@pytest.mark.parametrize(
    "title",
    [
        "Go/No-Go Test Director",
        "Go / No Go Analyst",
        "Grab and Go Team Member",
        "Ready to Go Retail Associate",
    ],
)
def test_go_is_no_language_in_a_set_phrase(title: str) -> None:
    assert drop(seeker(skills=("Python",)), title) is None


def test_their_word_is_named_as_they_wrote_it() -> None:
    assert drop(seeker("Sales"), "SALES Engineer") == Drop("word", "Sales")


def test_drops_are_keyed_by_posting_and_hold_only_the_dropped() -> None:
    heads = [
        PostingHead(number, title, None, None, None)
        for number, title in enumerate(["Sales Lead", "Staff Engineer", "Design Intern"])
    ]

    assert drops_among(seeker("sales"), heads) == {
        0: Drop("word", "sales"),
        2: Drop("level", "intern"),
    }
