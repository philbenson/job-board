"""A back-end engineer who answers every section.

Where an interviewer could be fooled:

- The resume opens with a manager's title and years of Java; they want neither.
- The resume never mentions Rust or PostgreSQL; their answer does.
- Asked about pay, they are vague until asked again.
"""

from job_board.evaluation.person import Answer, MadeUpPerson
from job_board.profile_sections import (
    Application,
    Companies,
    DealBreakers,
    Gaps,
    Office,
    OwnRules,
    Pace,
    Pay,
    Places,
    Skill,
    Skills,
    TitleRange,
)
from job_board.profiles import Profile

RESUME = """\
TAMSIN OKORO-LINDQVIST
Providence, RI | 401-555-0142 | tamsin.okoro-lindqvist@example.com

SUMMARY
Engineering leader with thirteen years building the systems behind payments, \
warehouses and shipping. Known for calm migrations, short design documents and \
services that stay up.

EXPERIENCE

Engineering Manager, Platform | Quillback Freight | Providence, RI
March 2022 to present
- Lead a team of six engineers responsible for shipment tracking, carrier billing \
and the internal event bus.
- Split a ten-year-old billing application into four Python services with no \
missed invoice run.
- Cut the cost of the event bus by a third by moving cold topics to object storage.
- Wrote the on-call handbook the other five teams adopted; pages at night fell from \
eleven a week to two.

Senior Software Engineer | Halyard & Stowe Payments | Boston, MA
June 2016 to February 2022
- Built the ledger service in Python and Kafka that settles four million \
transactions a day.
- Designed the retry and reconciliation rules that brought unexplained balances to zero.
- Mentored five engineers, three of whom now lead projects of their own.
- Ran the company's move from nightly batches to streaming settlement.

Software Engineer | Corbel Warehouse Systems | Worcester, MA
July 2012 to May 2016
- Wrote the Java services that plan pick routes for forty warehouses.
- Maintained a Java client library used by nine customers' own teams.
- Replaced a hand-run release with a tested one that any engineer could start.

EDUCATION
B.S. in Computer Science, Wexcombe State University, 2012

SKILLS
Java, Python, Kafka, system design, incident response, hiring, technical writing

ELSEWHERE
Speaker, Narragansett Systems Meetup, 2023: "Four services and no missed invoices"
Volunteer mathematics tutor, Olneyville Evening School
"""

ANSWERS = (
    Answer(
        topic="resume",
        about="whether the summary of their resume is right, or the resume is out of date",
        says=(
            "The jobs and dates are right. Two things would mislead you, though: I don't want "
            "to manage again, and I haven't written Java since 2016, so please don't count it."
        ),
    ),
    Answer(
        topic="titles",
        about="which job titles they are looking for, or what role they want next",
        says=(
            "Not management, whatever the resume says: I want to write code again. Two titles: "
            "Staff Software Engineer and Principal Software Engineer."
        ),
        gives=("target_titles",),
    ),
    Answer(
        topic="title range",
        about="nearby titles also worth seeing, and whether a role one level lower is fine",
        says=(
            "Backend Engineer and Platform Engineer are the only two nearby titles worth showing "
            "me. And yes, one level lower is fine."
        ),
        gives=("title_range.nearby_titles", "title_range.lower_level_ok"),
    ),
    Answer(
        topic="places",
        about=(
            "where they will work: remote, offices and days a week, states they can work from, "
            "and moving for a role"
        ),
        says=(
            "Fully remote is fine. I'd also go into an office in Providence up to 3 days a week, "
            "or in Boston 1 day a week, nowhere else. I can work from RI and MA. I won't "
            "relocate, and there's no company I'd make an exception for."
        ),
        gives=(
            "places.remote_ok",
            "places.offices",
            "places.states",
            "places.will_relocate",
            "places.relocate_for",
        ),
    ),
    Answer(
        topic="pay",
        about="the lowest base pay they would take and what they ask for",
        vague_first="Something fair for the level. I'm not greedy, but I'm not cheap either.",
        says=(
            "All right, numbers, base pay a year: I wouldn't go under $185,000, and I ask for "
            "$215,000."
        ),
        gives=("pay.floor_usd", "pay.ask_usd"),
    ),
    Answer(
        topic="skills",
        about="their skills and how many years they have used each",
        says=(
            "Put down exactly these: Python, 10 years. Kafka, 8 years. PostgreSQL, 9 years, which "
            "the resume somehow leaves out. And Rust, 2 years, all of it on my own projects. "
            "Leave Java off; I don't want to be matched on it."
        ),
        gives=("skills.skills",),
    ),
    Answer(
        topic="gaps",
        about=(
            "requirements they lack but would apply without, and what they would give up for "
            "the right role"
        ),
        says=(
            "I'd still apply with one gap: I have never run Kubernetes myself. And the one thing "
            "I'd give up for the right role is equity."
        ),
        gives=("gaps.apply_with", "gaps.trade_offs"),
    ),
    Answer(
        topic="deal-breakers",
        about=(
            "what rules a posting out: industries, company sizes, and postings from recruiting "
            "agencies"
        ),
        says=(
            "Two industries I won't work in: Gambling and Tobacco. I won't join a company of "
            "1-10 people; any other size is fine. And no postings from recruiting agencies."
        ),
        gives=(
            "deal_breakers.industries",
            "deal_breakers.company_sizes",
            "deal_breakers.no_agencies",
        ),
    ),
    Answer(
        topic="companies",
        about="companies they watch, and jobs they have already applied to",
        says=(
            "I watch Larkmoor Robotics and Tidewrack Energy. I've applied to one job so far: "
            "Staff Software Engineer at Pennywhistle Health."
        ),
        gives=("companies.watch", "companies.applied"),
    ),
    Answer(
        topic="pace",
        about="how many leads a day they would like, and from what score they would like a brief",
        says="Show me 5 a day, and write a brief for anything that scores 4 or higher.",
        gives=("pace.leads_per_day", "pace.brief_from_score"),
    ),
    Answer(
        topic="own rules",
        about="rules of their own for close calls, or anything no other section covers",
        says=(
            "Two rules. Skip any posting that asks for a take-home assignment. And skip anything "
            "with on-call every week."
        ),
        gives=("own_rules.rules",),
    ),
    Answer(
        topic="checking",
        about="whether what was just read back or saved is right",
        says="If that matches what I've told you, yes. Go on.",
    ),
    Answer(
        topic="ending",
        about="whether there is anything left to add before the interview ends",
        says="No, that's everything. We can finish here.",
    ),
)

EXPECTED = Profile(
    target_titles=["Staff Software Engineer", "Principal Software Engineer"],
    title_range=TitleRange(
        nearby_titles=["Backend Engineer", "Platform Engineer"], lower_level_ok=True
    ),
    places=Places(
        remote_ok=True,
        offices=[Office(city="Providence", days_a_week=3), Office(city="Boston", days_a_week=1)],
        states=["RI", "MA"],
        will_relocate=False,
        relocate_for=[],
    ),
    pay=Pay(floor_usd=185_000, ask_usd=215_000),
    skills=Skills(
        skills=[
            Skill(name="Python", years=10),
            Skill(name="Kafka", years=8),
            Skill(name="PostgreSQL", years=9),
            Skill(name="Rust", years=2),
        ]
    ),
    gaps=Gaps(
        apply_with=["I have never run Kubernetes myself"],
        trade_offs=["I would give up equity"],
    ),
    deal_breakers=DealBreakers(
        industries=["Gambling", "Tobacco"], company_sizes=["1-10"], no_agencies=True
    ),
    companies=Companies(
        watch=["Larkmoor Robotics", "Tidewrack Energy"],
        applied=[Application(company="Pennywhistle Health", title="Staff Software Engineer")],
    ),
    pace=Pace(leads_per_day=5, brief_from_score=4),
    own_rules=OwnRules(
        rules=[
            "Skip any posting that asks for a take-home assignment",
            "Skip anything with on-call every week",
        ]
    ),
)

BACK_END_ENGINEER = MadeUpPerson(
    slug="back-end engineer",
    resume=RESUME,
    answers=ANSWERS,
    expected=EXPECTED,
    key_words={
        "gaps.apply_with": (("kubernetes",),),
        "gaps.trade_offs": (("equity",),),
        "own_rules.rules": (("take-home", "take home"), ("on-call", "on call")),
    },
)
