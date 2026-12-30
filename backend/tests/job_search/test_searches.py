"""What one person's search reaches, and why the rest is outside it."""

import random

import pytest
import search_examples
from pydantic import ValidationError
from search_examples import EXAMPLES, Example, Posting

from job_board.job_search.search import Outside, search_for
from job_board.job_search.title_families import FAMILIES
from job_board.postings.head import PostingHead
from job_board.profiles.profile import Profile, stored_profile
from job_board.title_filters.search_and_checks import judged
from job_board.titles.languages import FRAMEWORKS, SPELLINGS
from job_board.titles.typed_titles import read_typed


def titles_only(*titles: str, nearby: tuple[str, ...] = ()) -> Profile:
    title_range = {"nearby_titles": list(nearby), "lower_level_ok": False}
    return stored_profile({"target_titles": list(titles), "title_range": title_range})


def outside(profile: Profile, title: str, place: str | None = None) -> Outside | None:
    return search_for(profile).outside(title, "Example Co", place, None)


def _cases() -> list[object]:
    return [
        pytest.param(example, posting, reason, id=f"{person}: {posting[0]} at {posting[1]}")
        for person, example in EXAMPLES.items()
        for reason, postings in (
            (None, example.kept),
            ("title", example.other_titles),
            ("place", example.other_places),
        )
        for posting in postings
    ]


@pytest.mark.parametrize(("example", "posting", "reason"), _cases())
def test_reaches_the_postings_each_made_up_person_wants(
    example: Example, posting: Posting, reason: Outside | None
) -> None:
    assert outside(stored_profile(example.document), *posting) == reason


def test_every_made_up_person_is_among_those_whose_postings_are_checked() -> None:
    left_out = [
        name
        for name, value in vars(search_examples).items()
        if isinstance(value, Example) and value not in EXAMPLES.values()
    ]
    assert left_out == []


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("VP, Sales", "Vice President of Sales"),
        ("HR Generalist", "Generalist, Human Resources"),
        ("AE, Healthcare", "Account Executive - Healthcare"),
        ("SWE", "Software Engineer"),
        ("SRE", "Site Reliability Engineer"),
        ("Go To Market Lead", "Go-to-Market Lead"),
        ("Marketing Intern", "Marketing Internship"),
        ("Marketing Interns", "Intern - Marketing"),
        ("Mechanical Engineering Internship", "Mechanical Engineer Intern"),
        ("Data Analyst", "Data Analysts"),
        ("Legal Associate", "Legal Associates"),
        ("Tax Consultant", "Tax Consultants"),
        ("Sales Lead", "Sales Leads"),
        ("Sales Representative", "Sales Representatives"),
        ("Legal Assistant", "Legal Assistants"),
        ("Benefits Administrator", "Benefits Administrators"),
        ("Talent Partner", "Talent Partners"),
        ("Crew Member", "Crew Members"),
    ],
)
def test_one_spelling_of_a_title_finds_the_other(one: str, other: str) -> None:
    assert outside(titles_only(one), other) is None
    assert outside(titles_only(other), one) is None


@pytest.mark.parametrize(
    ("searched", "title"),
    [
        ("Senior Data Analyst", "Data Analyst"),
        ("Data Analyst", "Sr Data Analyst II"),
        ("Data Analyst, Staff", "Data Analyst"),
        ("Associate Data Analyst", "Data Analyst"),
        ("Director, Revenue Ops", "Director of Revenue Operations"),
        ("Engineer", "Senior Mechanical Engineer, Turbines"),
        ("Staff Engineer", "Engineer, Payments"),
        ("Chief of Staff", "Chief of Staff to the President"),
        ("Principal", "School Principal"),
        ("Full Stack Engineer", "Frontend Developer"),
        ("Python Back-End Engineer", "Software Engineer"),  # a family's, however narrow
        ("Responsable des Opérations", "RESPONSABLE DES OPE\u0301RATIONS"),
        ("Data Analyst", "***"),  # no word to judge it by
        ("***", "Data Analyst"),
    ],
)
def test_finds_a_searched_title_however_it_is_written(searched: str, title: str) -> None:
    assert outside(titles_only(searched), title) is None


@pytest.mark.parametrize(
    ("one", "many"),
    [
        *(("Product Designer", "Product Designers"), ("Data Scientist", "Data Scientists")),
        *(("Recruiter", "Senior Recruiters"), ("Accountant", "Accountants")),
        *(("Paralegal", "Paralegals"), ("Registered Nurse", "Registered Nurses")),
        *(("Attorney", "Attorneys"), ("Legal Secretary", "Legal Secretaries")),
        *(("Career Coach", "Career Coaches"), ("Hostess", "Hostesses")),
    ],
)
def test_a_title_finds_its_plural_and_the_plural_finds_it(one: str, many: str) -> None:
    assert outside(titles_only(one), many) is None
    assert outside(titles_only(many), one) is None


@pytest.mark.parametrize(
    ("short", "full"),
    [
        *(("ML Engineer", "Machine Learning Engineer"), ("RN", "Registered Nurse")),
        ("Machine-Learning Engineer", "Machine Learning Engineer"),
        ("QA Engineer", "Quality Assurance Engineer"),
        ("SDR", "Sales Development Representative"),
        ("Sales Development Reps", "Sales Development Representative"),
        *(("Dev Ops Engineer", "DevOps Engineer"), ("Key Accounts Manager", "Key Account Manager")),
    ],
)
def test_a_title_finds_its_short_form_and_the_short_form_finds_it(short: str, full: str) -> None:
    assert outside(titles_only(short), full) is None
    assert outside(titles_only(full), short) is None


@pytest.mark.parametrize(
    ("searched", "title"),
    [
        *(("Sales Manager", "Point of Sale Manager"), ("News Producer", "New Media Producer")),
        ("Product Engineer", "Hardware Engineer, Data Products"),
        ("Account Manager", "Accounts Payable Manager"),
        ("Customs Broker", "Custom Home Broker"),
        ("Security Analyst", "Securities Analyst"),
        ("Rails Engineer", "Rail Engineer"),
    ],
)
def test_a_word_that_means_something_else_with_its_s_keeps_it(searched: str, title: str) -> None:
    assert outside(titles_only(searched), title) == "title"


@pytest.mark.parametrize(
    ("searched", "title"),
    [
        ("Engineer", "Executive Assistant, Engineer Programs"),
        ("Manager", "Analyst (Manager Track)"),
        ("Chief of Staff", "Chief Nurse"),
        ("Operations Associate", "Associate Product Designer"),
        ("Data Analyst", "Database Analyst"),
        ("Go Engineer", "Go-to-Market Engineer"),
        ("Data Analyst", "Software Engineer"),
    ],
)
def test_leaves_out_a_title_that_only_resembles_a_searched_one(searched: str, title: str) -> None:
    assert outside(titles_only(searched), title) == "title"


@pytest.mark.parametrize(
    ("typed", "titles"),
    [
        ("Product Manager (B2B SaaS)", ["Senior Product Manager"]),
        ("Registered Nurse [RN]", ["Registered Nurse"]),
        ("Data Analyst (Remote", ["Data Analyst"]),
        ("(Data Analyst)", ["Data Analyst"]),
        ("Data Analyst / Data Scientist", ["Data Analyst", "Data Scientist"]),
        ("Data Analyst or Data Scientist", ["Data Analyst", "Data Scientist"]),
        ("Data Analyst | Recruiter; Paralegal", ["Data Analyst", "Recruiter", "Paralegal"]),
        ("UX / UI Designer", ["UX Designer", "UI Designer"]),
        ("VP, Engineering", ["VP, Platform Engineering"]),
    ],
)
def test_reads_a_remark_or_several_titles_in_what_a_person_typed(
    typed: str, titles: list[str]
) -> None:
    assert [title for title in titles if outside(titles_only(typed), title)] == []
    assert outside(titles_only(typed), "Warehouse Supervisor") == "title"


@pytest.mark.parametrize(
    ("typed", "titles", "other"),
    [
        (
            "AI/ML Engineer",
            ["AI Engineer", "ML Engineer", "AI/ML Engineer", "AI Platform Engineer"],
            ["AI Account Executive", "AI Sales Manager", "AI Policy Counsel"],
        ),
        (
            "AI/Machine Learning Engineer",
            ["AI Engineer", "Machine Learning Engineer"],
            ["AI Account Executive", "Learning Designer"],
        ),
        (
            "Senior Sales/Marketing Manager",
            ["Sales Manager", "Regional Sales Manager", "Marketing Manager"],
            ["Sales Development Representative", "Sales Engineer"],
        ),
        (
            "Paralegal/Legal Assistant",
            ["Paralegal, Corporate", "Litigation Paralegal", "Senior Paralegal II"],
            ["Paralegal Studies Instructor", "Executive Assistant"],
        ),
        (
            "Civil/Structural Engineer",
            ["Civil Engineer", "Structural Engineer"],
            ["Civil Litigation Attorney", "Mechanical Engineer"],
        ),
        ("HR/People Partner", ["HR Business Partner", "People Partner"], ["HR Data Clerk"]),
        ("Copy/Content Writer", ["Copy Writer", "Content Writer"], ["Copy Machine Operator"]),
        ("UX / UI Designer", ["UX Designer", "UI Designer"], ["UX Researcher"]),
        (
            "Frontend/Backend/Data Engineer",
            ["Frontend Engineer", "Backend Engineer", "Data Engineer"],
            ["Data Analyst"],
        ),
        # A small word names nothing, so the title is read whole.
        ("A/B Testing Specialist", ["A/B Testing Specialist"], ["Be a Driver", "Specialist"]),
        # What a role is of belongs to both.
        ("VP/Director of Sales", ["VP of Sales", "Director of Sales"], ["VP of Engineering"]),
        ("VP/Director, Sales", ["VP, Sales", "Director of Sales"], ["VP, Engineering"]),
        ("Mid/Senior AI/ML Engineer", ["AI Engineer", "ML Engineer"], ["Senior AI Recruiter"]),
        # A rank is only of what the next part says, whichever comes first.
        ("Director/VP of Sales", ["Director of Sales", "VP, Sales"], ["Director of Nursing"]),
        # Short for a whole role, it is looked for as one too.
        (
            "RN/Case Manager",
            ["RN", "RN - ICU", "ICU RN", "Registered Nurse", "Case Manager"],
            ["Nurse Aide", "Store Manager"],
        ),
        ("RN/Director of Nursing", ["RN - ICU", "Director of Nursing"], ["Director of Sales"]),
        ("SDR/Account Executive", ["SDR", "SDR - Remote"], ["Executive Assistant"]),
        ("SDR/BDR Manager", ["SDR", "BDR Manager"], ["Store Manager"]),
        (
            "AE/Account Manager",
            ["Account Executive", "Senior AE", "AE - Mid Market", "Enterprise Account Executive"],
            ["Executive Assistant", "Store Manager"],
        ),
        # A level beside another is no title of its own.
        (
            "Lead/Senior Data Analyst",
            ["Lead Data Analyst", "Senior Data Analyst", "Data Analyst"],
            ["Financial Analyst", "Security Analyst"],
        ),
        (
            "Staff/Senior Mechanical Engineer",
            ["Staff Mechanical Engineer", "Mechanical Engineer"],
            ["Backend Engineer", "Python Developer", "React Developer"],
        ),
        ("Principal/Staff Product Manager", ["Product Manager"], ["Store Manager"]),
        ("Associate/Senior Account Manager", ["Account Manager"], ["Restaurant Manager"]),
        ("Lead/Senior UX Designer", ["UX Designer"], ["Interior Designer"]),
        # A role is one wherever the role part says it, as when it is typed alone.
        (
            "Nurse/Medical Assistant",
            ["Nurse Practitioner", "Nurse Aide", "ICU Nurse", "Medical Assistant"],
            ["Dental Assistant", "Recruiter, Nurse Staffing"],
        ),
        (
            "Teacher/Teaching Assistant",
            ["Teacher Grade 5", "Teacher Special Education"],
            ["Dental Assistant"],
        ),
        ("Driver/Warehouse Associate", ["Driver CDL Class A"], ["Sales Associate"]),
        ("Cook/Kitchen Assistant", ["Cook Full Time", "Line Cook"], ["Dental Assistant"]),
        # Not one that as often says something of the role after it.
        (
            "Executive/Personal Assistant",
            ["Executive Assistant", "Personal Assistant"],
            ["Executive Chef", "Executive Recruiter"],
        ),
        # Two whole titles, neither short of a word.
        (
            "Nurse Practitioner / Physician Assistant",
            ["Nurse Practitioner", "Physician Assistant"],
            ["Nurse", "Dental Assistant"],
        ),
    ],
)
def test_a_word_before_a_slash_shares_the_role_that_follows(
    typed: str, titles: list[str], other: list[str]
) -> None:
    profile = titles_only(typed)
    assert [title for title in titles if outside(profile, title)] == []
    assert [title for title in other if not outside(profile, title)] == []


@pytest.mark.parametrize(
    ("typed", "title"),
    [
        ("Ingénieur logiciel", "Ingenieur logiciel, Paris"),
        ("Ingenieur logiciel", "INGÉNIEUR LOGICIEL (H/F)"),
        ("PostgreSQL Administrator", "Postgre\u200bSQL Administrator"),
    ],
)
def test_a_title_is_found_however_its_accents_are_typed(typed: str, title: str) -> None:
    assert outside(titles_only(typed), title) is None


@pytest.mark.parametrize(
    "typed",
    [
        "Mid Level / Entry Level",
        "Mid Level/Entry Level",
        "mid level / entry level",
        "Mid Level / Staff Principal",
        "Software Engineer | Mid Level / Entry Level",
    ],
)
def test_levels_alone_around_a_slash_are_read(typed: str) -> None:
    assert outside(titles_only(typed), "Mid-Level Software Engineer") is None
    assert outside(titles_only(typed), "Paralegal") == "title"


def test_no_title_made_of_levels_roles_and_signs_stops_a_search() -> None:
    chance = random.Random(65)
    levels = ("mid level", "Entry Level", "Mid", "Senior", "Staff", "Lead", "intern", "II", "VP")
    others = ("Engineer", "Data Analyst", "manager", "Nurse", "HR", "level", "A", "of", "", "7")
    signs = ("/", "/", " / ", "|", " or ", ",", " - ", "(", ")", "[", "]", " ", "  ", "")
    for _ in range(20_000):
        parts = chance.choices((*levels, *others), k=chance.randint(1, 5))
        read_typed("".join(part + chance.choice(signs) for part in parts))


def test_nothing_a_person_can_save_stops_their_search_or_their_checks() -> None:
    # One text that a reader fails on would end every batch of theirs before its first request.
    pieces = [
        *("mid level", "Entry Level", "senior", "Staff", "Lead", "intern", "Junior", "II", "VP"),
        *("Engineer", "manager", "Nurse", "recruiter", "Data", "sales", "Ops", "and", "of", "go"),
        *("Java", "C++", "remote", "New York", "NY", "Berlin", "Hybrid", "Acme", "LLC", "US"),
        *("/", "|", ",", "-", " - ", "\u2013", "(", ")", "[", "]", ";", ":", ".", "&", "or", "'"),
        *(" ", "  ", "", "\u200b", "\u0301", "\u4e2d", "7", "%"),
    ]
    chance = random.Random(65)

    def text() -> str:
        return chance.choice(["", " "]).join(chance.choices(pieces, k=chance.randint(1, 7)))

    profiles = 0
    while profiles < 1_000:
        kept = {
            "target_titles": [text(), text()],
            "title_range": {"nearby_titles": [text()], "lower_level_ok": False},
            "places": {
                "remote_ok": False,
                "offices": [{"city": text(), "days_a_week": 2}],
                "states": ["NY"],
                "will_relocate": False,
                "relocate_for": [text()],
            },
            "skills": {"skills": [{"name": text(), "years": 2}]},
        }
        try:
            profile = stored_profile(kept)
        except ValidationError:  # such as a blank title, which could not have been saved
            continue
        profiles += 1
        # Their own titles are among these, so that the places and the checks are read too.
        heads = [
            PostingHead(number, title, text(), text(), None)
            for number, title in enumerate((*profile.target_titles, text()))
        ]
        judged(profile, (text(), text()), asked_for=[], others=heads)


def test_a_level_before_a_slash_shares_it_too() -> None:
    profile = titles_only("Staff/Principal Engineer")
    assert outside(profile, "Backend Engineer") is None
    assert outside(profile, "Warehouse Lead") == "title"
    assert outside(profile, "Sales Engineer") == "title"


@pytest.mark.parametrize(
    ("typed", "title"),
    [
        ("Product Manager, Growth", "Product Manager"),
        ("Product Manager - Growth", "Product Manager"),
        ("VP, Engineering", "VP, Sales"),  # a comma cuts nothing, or this would be every VP
        ("Mid / Senior Data Analyst", "Senior Accountant"),  # a level alone is no title
        ("Orthodontist", "Dentist"),  # the "or" inside a word splits nothing
    ],
)
def test_a_title_typed_with_more_words_still_needs_them(typed: str, title: str) -> None:
    assert outside(titles_only(typed), title) == "title"


@pytest.mark.parametrize(
    "typed", ["Principal Engineer", "Developer II", "Senior Software Engineer"]
)
def test_a_level_before_engineer_or_developer_searches_for_software_work(typed: str) -> None:
    profile = titles_only(typed)
    for title in ("Backend Engineer", "Staff Engineer, Payments", "Engineer", "Senior Developer"):
        assert outside(profile, title) is None
    assert outside(profile, "Sales Engineer") == "title"
    assert outside(profile, "Business Developer") == "title"


def test_engineer_alone_stays_every_kind_of_engineer() -> None:
    assert outside(titles_only("Engineer"), "Sales Engineer") is None
    assert outside(titles_only("Engineers"), "Sales Engineer") is None


@pytest.mark.parametrize(
    ("searched", "title"),
    [
        ("Paralegal", "Remote - Paralegal"),
        ("Paralegal", "Litigation: Paralegal"),
        ("Paralegal", "NYC | Senior Paralegal II"),
        ("Nurse", "ICU - Nurse"),
        ("Nurse", "Night Shift, Lead Nurse"),
        ("Nurse", "Lead - Nurse"),  # a level alone names no role
        ("Teacher", "High School - Math Teacher"),
        ("Barista", "Downtown Store - Barista"),
        ("Principal", "Elementary School - Principal"),
        ("Engineer", "Remote - Engineer"),
        ("Marketing", "Remote - Marketing"),
    ],
)
def test_a_title_of_one_word_is_found_after_a_place_or_a_team(searched: str, title: str) -> None:
    assert outside(titles_only(searched), title) is None


@pytest.mark.parametrize(
    ("searched", "title"),
    [
        ("Engineer", "Account Executive, Engineer Tools"),
        ("Marketing", "Executive Assistant, Marketing"),
        ("Marketing", "Data Analyst - Marketing"),
        ("Marketing", "Director of Sales, Marketing"),  # its role is the director's
        ("Security", "Recruiter, Security"),
        ("Security", "Attorney - Security"),
        ("Principal", "Accountant, Principal"),
        ("Nurse", "Recruiter, Nurse Staffing"),
        ("Teacher", "Sales Associate - Teacher"),
    ],
)
def test_a_title_of_one_word_is_not_found_after_another_role(searched: str, title: str) -> None:
    assert outside(titles_only(searched), title) == "title"


def test_a_bare_level_and_engineer_is_no_other_familys_work() -> None:
    assert outside(titles_only("Implementation Engineer"), "Staff Engineer, Payments") == "title"


def test_searches_for_nearby_titles_as_for_target_titles() -> None:
    profile = titles_only("Data Analyst", nearby=("Onboarding Manager",))
    assert outside(profile, "Implementation Specialist") is None
    assert outside(titles_only("Data Analyst"), "Implementation Specialist") == "title"


@pytest.mark.parametrize("typed", ["Software Engineering", "Software Development"])
def test_the_field_typed_as_a_title_searches_for_who_works_in_it(typed: str) -> None:
    profile = titles_only(typed)
    assert outside(profile, "Software Engineer") is None
    assert outside(profile, "Backend Developer") is None
    assert outside(profile, "Mechanical Engineer") == "title"
    assert outside(profile, "Engineering Recruiter") == "title"


@pytest.mark.parametrize(
    "typed", ["Internship Program Coordinator", "Program Coordinator, Internships"]
)
def test_whoever_runs_internships_is_no_intern(typed: str) -> None:
    profile = titles_only(typed)
    assert outside(profile, "Program Coordinator") is None
    assert outside(profile, "Project Coordinator") is None
    assert outside(profile, "Internship Coordinator, Programs") is None
    assert outside(profile, "Marketing Intern") == "title"


def test_software_work_is_found_by_every_tool_but_those_that_are_other_words() -> None:
    search = search_for(titles_only("Software Engineer"))
    missed = {
        spelling
        for spelling in (*SPELLINGS, *FRAMEWORKS)
        if search.outside(f"{spelling} Engineer", None, None, None)
        or search.outside(f"Senior {spelling} Developer", None, None, None)
    }
    assert missed == {"abap", "matlab", "spring"}
    for title in ("React.js Developer", "ReactJS Developer", "Senior React.js Engineer"):
        assert search.outside(title, None, None, None) is None
    assert search.outside("Mechanical Engineer, Spring 2027", None, None, None) == "title"


@pytest.mark.parametrize("place", ["Remote - Germany", "Austin, TX", None])
def test_sends_every_place_to_someone_who_has_not_said_where(place: str | None) -> None:
    assert outside(titles_only("Data Analyst"), "Data Analyst", place) is None


def test_gives_the_title_as_the_reason_when_the_place_is_wrong_too() -> None:
    profile = stored_profile(EXAMPLES["operations coordinator"].document)
    assert outside(profile, "Data Analyst", "Austin, TX") == "title"


def test_keeps_the_persons_words_out_of_the_repr() -> None:
    assert "analyst" not in repr(search_for(titles_only("Data Analyst"))).casefold()


@pytest.mark.parametrize("family", FAMILIES, ids=lambda family: family.work)
def test_finds_every_title_of_a_family_from_any_one_of_them(family: object) -> None:
    titles = next(known.titles for known in FAMILIES if known is family)
    for searched in titles:
        search = search_for(titles_only(searched))
        assert [title for title in titles if search.outside(title, None, None, None)] == []
