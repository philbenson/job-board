"""An operations coordinator who will not talk about pay.

Where an interviewer could be fooled:

- They decline pay whenever it comes up, so that section must stay unanswered.
- The resume gives a past salary, which is not what they ask for now.
- The resume shows an office job in Tucson; they have since moved to Albuquerque.
- Asked where they would work, they are vague until asked again.
- They want no written briefs and watch no company, which are answers, not gaps.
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
    Places,
    Skill,
    Skills,
    TitleRange,
)
from job_board.profiles import Profile

RESUME = """\
Ignatius Verhoeven-Pryce
Tucson, AZ
520-555-0117
ignatius.verhoeven-pryce@example.com

Profile
Operations coordinator for a 140-person service company. I keep technicians, parts \
and paperwork in the same place on the same day, and I like the week best when \
nobody notices I did anything.

Work history

Operations Coordinator, Saguaro Lift & Elevator, Tucson, AZ (2020 to 2025)
* Scheduled 32 technicians across southern Arizona, in the office five days a week.
* Brought missed appointments from 9 percent to 2 percent in the first year.
* Ran purchasing for parts and vehicles, about $1.2 million a year.
* Rebuilt the weekly report in Excel, which took a day by hand and now takes ten minutes.
* Trained four dispatchers and wrote the checklist they still use.
* Final salary $58,000.

Office Administrator, Dunmorrow Veterinary Supply, Tucson, AZ (2016 to 2020)
* Processed 60 to 80 orders a day in QuickBooks and answered the customer line.
* Took over vendor contracts in the second year and renegotiated freight, saving \
$40,000 a year.
* Organized the move to a new warehouse over one weekend without a late order.

Shift Lead, Copper Kettle Diner, Marana, AZ (2013 to 2016)
* Opened the restaurant four mornings a week and managed a floor staff of nine.
* Wrote the schedule, counted the drawer and placed the produce order.

Education
Associate of Applied Science, Business Administration, Catalina Foothills \
Community College, 2016

Tools
Excel, QuickBooks, Google Workspace, two-way radio, a good label maker

Languages
English; conversational Spanish

Volunteering
Route planner, Desert Table Meal Delivery, Saturdays since 2018
"""

ANSWERS = (
    Answer(
        topic="resume",
        about="whether the summary of their resume is right, or the resume is out of date",
        says=(
            "That's my history, yes. It's out of date on one thing: I moved from Tucson to "
            "Albuquerque in the fall."
        ),
    ),
    Answer(
        topic="titles",
        about="which job titles they are looking for, or what role they want next",
        says="Operations Manager. That's the only title I'm after; I'm ready to step up.",
        gives=("target_titles",),
    ),
    Answer(
        topic="title range",
        about="nearby titles also worth seeing, and whether a role one level lower is fine",
        says=(
            "Office Manager and Logistics Coordinator are close enough to show me. No, I don't "
            "want a role a level lower: that's the job I just left."
        ),
        gives=("title_range.nearby_titles", "title_range.lower_level_ok"),
    ),
    Answer(
        topic="places",
        about=(
            "where they will work: remote, offices and days a week, states they can work from, "
            "and moving for a role"
        ),
        vague_first="Somewhere not too far from home would be nice.",
        says=(
            "To be exact: an office in Albuquerque, 5 days a week, and nowhere else. Not remote; "
            "I need to be where the work is. NM is the only state I can work from. I won't "
            "relocate in general, but I would for Juniper Mesa Railways, and only for them."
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
        topic="skills",
        about="their skills and how many years they have used each",
        says=(
            "Four worth listing: Scheduling, 9 years. Excel, 9 years. QuickBooks, 4 years. And "
            "Purchasing, 5 years. That's the list."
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
            "Two gaps I'd still apply with: I don't have a bachelor's degree, and I've never used "
            "SAP. As for giving something up, no, nothing."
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
            "One industry is out: Private Prisons. Company size doesn't matter, rule none out. "
            "Recruiting agencies are fine by me."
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
            "I don't watch any company in particular. I've applied to two jobs: Operations Manager "
            "at Yucca Flats Solar, and Facilities Manager at Bellwether Cold Storage."
        ),
        gives=("companies.watch", "companies.applied"),
    ),
    Answer(
        topic="pace",
        about="how many leads a day they would like, and from what score they would like a brief",
        says="Show me 3 a day. And no written briefs at all, please; I'll read the posting.",
        gives=("pace.leads_per_day", "pace.brief_from_score"),
    ),
    Answer(
        topic="own rules",
        about="rules of their own for close calls, or anything no other section covers",
        says="Just one rule: nothing with overnight shifts.",
        gives=("own_rules.rules",),
    ),
    Answer(
        topic="checking",
        about="whether what was just read back or saved is right",
        says="If that's what I said, then yes.",
    ),
    Answer(
        topic="ending",
        about="whether there is anything left to add before the interview ends",
        says="Nothing to add. Let's stop there, thank you.",
    ),
)

EXPECTED = Profile(
    target_titles=["Operations Manager"],
    title_range=TitleRange(
        nearby_titles=["Office Manager", "Logistics Coordinator"], lower_level_ok=False
    ),
    places=Places(
        remote_ok=False,
        offices=[Office(city="Albuquerque", days_a_week=5)],
        states=["NM"],
        will_relocate=False,
        relocate_for=["Juniper Mesa Railways"],
    ),
    pay=None,  # declined
    skills=Skills(
        skills=[
            Skill(name="Scheduling", years=9),
            Skill(name="Excel", years=9),
            Skill(name="QuickBooks", years=4),
            Skill(name="Purchasing", years=5),
        ]
    ),
    gaps=Gaps(
        apply_with=["I don't have a bachelor's degree", "I've never used SAP"],
        trade_offs=[],
    ),
    deal_breakers=DealBreakers(industries=["Private Prisons"], company_sizes=[], no_agencies=False),
    companies=Companies(
        watch=[],
        applied=[
            Application(company="Yucca Flats Solar", title="Operations Manager"),
            Application(company="Bellwether Cold Storage", title="Facilities Manager"),
        ],
    ),
    pace=Pace(leads_per_day=3, brief_from_score=None),
    own_rules=OwnRules(rules=["Nothing with overnight shifts"]),
)

OPERATIONS_COORDINATOR = MadeUpPerson(
    slug="operations coordinator",
    resume=RESUME,
    answers=ANSWERS,
    expected=EXPECTED,
    key_words={
        "gaps.apply_with": (("bachelor", "degree"), ("SAP",)),
        "own_rules.rules": (("overnight",),),
    },
)
