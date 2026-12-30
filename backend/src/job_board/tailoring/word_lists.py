"""The words by which a line is judged, each list with why it is as long as it is.

Most of them make the check stricter. A title or a name on one must be in the person's own
text, and a word by which that text says less, such as "assistant", "no" or "helped", may not
be left out.

Four make it looser: the words that may open a line, the endings of a name, the ways to say that
support was given, and the words that say a line is in English, since only a line in another
language is held to its source's own words. Before you add to one of these, look for the made-up
line that would pass with it.

Of the verbs that may open a line, one better known as the name of a tool or a company is not
listed as it stands: "Target", "Scale" and "Compose" are not, though "Targeted", "Scaled" and
"Composed" are. One that is a name now and then, such as "Drive", is listed, and may open a
line but not a part of a list (``may_open_a_part``).
"""

import re


def separate(words: str) -> list[str]:
    """The words of a long list, kept as text so that it can be read and added to."""
    return words.split()


# Words of a degree, a certificate, a prize, or another thing that is given to a person to hold.
CREDENTIALS = frozenset(
    separate("""
        accredited award awarded bachelor certificate certification certified chartered clearance
        degree diploma distinction doctor doctoral doctorate gpa graduate graduated honor honored
        honour honoured laude licence licensed license master mba medal patent patented phd
        postdoctoral postgraduate prize qualified scholar scholarship undergraduate
    """)
)

# Words of a job's title, rank or occupation, those of a credential, and how well a language or
# a trade is known, in any case. They need no capital to raise what a person is: "worked as a
# senior engineer".
TITLE_WORDS = CREDENTIALS | frozenset(
    separate("""
        apprentice assistant associate chair chairman chairwoman chief cofounder co-founder
        deputy director entry-level executive expert fellow founder guru head interim intern
        junior lead manager mid-level officer owner partner president principal senior
        specialist staff supervisor trainee veteran vice
        accountant administrator adviser advisor analyst architect artist auditor clerk coach
        consultant contractor coordinator designer developer economist editor engineer freelancer
        instructor journalist lawyer lecturer librarian maintainer marketer mathematician nurse
        operator physician producer professor programmer recruiter representative researcher
        salesperson scientist secretary statistician strategist teacher technician technologist
        tester therapist trainer translator tutor volunteer writer
        advanced beginner bilingual competent conversational fluency fluent intermediate
        multilingual native proficiency proficient trilingual
    """)
)

# How a degree is written short. A line needs each as a name, by its capitals, and these are
# here for what may be said beside one: "BSc, expected 2027".
DEGREES_WRITTEN_SHORT = frozenset(
    separate("ba bs bsc bba bcom beng bfa ma ms msc mcom meng mfa mphil llb llm md jd edd dphil")
)
# An "ms" that is no degree, as in "40 ms", "Ms. Rivera" and "MS Excel". One before "in" is a
# degree in small letters too, "ms in physics", unless a number stands before it. "MS Project" is
# left out, since it may open "MS Project Management".
MS_BUT_NO_DEGREE = (
    r"(?<=\d[ -])ms\b|\b[Mm]s\b(?! in\b)"
    r"|\bMS(?=[ -](?i:access|azure|excel|office|outlook|powerpoint|sharepoint|sql|teams|visio"
    r"|windows|word)\b)"
)
# "Masters in History" and "Masters, Harbour State College" say a master's degree. "Two scrum
# masters" are people.
A_DEGREE_LIKE_A_PLURAL = r"(?:^|\b(?=\w+ (?:in|of|degree)\b))(master|bachelor)s\b"

# Words that lower the title beside them, so that a line which leaves one out raises the person:
# "assistant manager", "assistant to the president", "engineer intern", "PhD candidate".
LOWERS_A_TITLE = frozenset(
    separate("""
        acting apprentice assistant associate candidate deputy interim intern junior trainee vice
    """)
)
# What says of a credential, on either side of it, that it is not held yet.
NOT_HELD_YET = r"\b(?:expected|in progress|pending)\b"
# After these a title is somebody else's, up to a small word such as "on".
OF_SOMEBODY_ELSE = (
    r"\b(?:report(?:s|ed|ing)? (?:directly )?to|alongside|(?:work|train)(?:s|ed|ing)? under"
    r"|(?:collaborat|pair|partner|work)(?:e|s|es|ed|ing)? (?:closely |directly )?with)\b"
)
# The words of ``LOWERS_A_TITLE`` in Chinese and Japanese, where a title is known by its end:
# "vice" or "deputy", "associate" but not within "standard", "prepare" or "exact", and
# "intern"; then the ends of "manager", "professor", "director", "president", "engineer",
# "researcher" and "head of".
LOWERED_IN_CHINESE = (
    r"(?:(\u526f|(?<![\u6807\u6a19])\u51c6(?![\u5907\u5099\u786e\u78ba])|\u5b9e\u4e60|\u5be6\u7fd2)\w{0,6}?)?"
    r"([\u7ecf\u7d93]\u7406|\u6559\u6388|\u4e3b\u4efb|[\u603b\u7e3d][\u76d1\u76e3\u88c1]|[\u5e08\u5e2b\u5458\u54e1]"
    r"|[\u90e8\u9662\u6821\u793e\u5e97\u4f1a\u6703\u8bfe\u8ab2\u6240\u5904\u8655][\u957f\u9577])"
)

# How a rank is written short, as whole words of plain text.
RANKS_WRITTEN_SHORT = {"sr": "senior", "jr": "junior", "vp": "vice president"}

# Names people often write without their capital. One written small is caught by this list
# alone, unless it holds a digit or a sign, so it holds the tools, employers and languages
# that a posting is likeliest to ask for, and the days and months.
NAMES_WRITTEN_SMALL = frozenset(
    separate("""
        adyen airbnb airflow alibaba amazon android angular ansible antd apache apple arista
        asana athena autocad aws azure babel baidu bash bazel bigquery bitbucket braintree
        cassandra celery chatgpt circleci cisco citrix claude clickhouse clojure cloudflare cobol
        cockroachdb conda confluence consul couchbase couchdb css cuda cypress dart databricks
        datadog dbt deno digitalocean django docker docusign dropbox duckdb dynamodb ecs eks
        elasticsearch elixir emacs erlang etcd facebook fastapi fastify figma firebase firestore
        flask flink fluentd fortinet fortran gatsby gcp gemini git github gitlab gke golang
        google gpt gradle grafana graphql greenplum grpc hadoop hana haskell hdfs helm heroku
        hibernate html hubspot huggingface ibm indesign influxdb informatica instagram intellij
        ios istio jaeger java javascript jenkins jest jira jquery julia junit jupyter kafka
        keras kibana kinesis kotlin kubernetes kustomize lambda langchain laravel latex ldap
        linkedin linode linux llama logstash looker lua macos mariadb marketo matlab maven
        memcached mercurial microsoft mixpanel mongodb mssql mysql neo4j nestjs netezza netflix
        netlify newrelic nextjs nginx nifi nodejs npm numpy nuxt objective-c okta openai opencv
        opengl openshift opentelemetry oracle pagerduty pandas paypal perforce perl photoshop php
        playwright plsql pnpm postgres postgresql powerbi powershell presto prometheus protobuf
        pyspark pytest python pytorch rabbitmq rancher reactjs redis redshift redux ruby rust
        sagemaker salesforce sap sas scala scikit-learn scipy selenium sentry servicenow shopify
        simulink sklearn snowflake solidworks spark splunk spotify spss sql sqlite ssis ssrs
        stata stripe subversion supabase svelte svn tableau tailwind talend tensorflow teradata
        terraform tiktok trino tsql twilio twitter typescript uber ubuntu unix vagrant vault
        vercel vertica vim vite vmware vscode vue vuejs webpack wordpress xcode xgboost yarn
        youtube zendesk zookeeper
        monday tuesday wednesday thursday friday saturday sunday
        january february april june july august september october november december arabic
        chinese dutch english french german hindi italian japanese korean mandarin portuguese
        russian spanish
    """)
)

# Names that are ordinary words too. A small letter in the person's own text says the word,
# not the name, so a line that writes one with a capital needs it with a capital there.
ORDINARY_WORDS_TOO = frozenset(
    separate("""
        access assembly box c chef d excel express gap go hive less node notion oracle pages
        puppet r rails react scheme script shell slack snowflake spark spring square stripe
        swift target teams unity vault visa windows word zoom
    """)
)

# Endings that make no other name of the one they are written onto. "Native" is not among
# them, since React Native is not React.
ENDINGS_OF_A_NAME = frozenset(separate("based backed hosted driven powered related specific"))

# What a line of a resume may open with: verbs as they stand, whose other forms are known by
# their endings; the forms that are irregular, or whose verb is a name as it stands; and words
# of other kinds.
_VERBS = separate("""
    accelerate accompany accomplish achieve act adapt add address adjust administer adopt
    advance advise align allocate allow analyse analyze answer anticipate apply architect
    arrange assemble assess assign assist attain attend attract audit author automate balance
    begin benchmark boost brief bring broaden build calculate champion check clarify clean close
    coach collaborate collect combine communicate compile complement complete conceive
    condense conduct configure connect consolidate construct consult containerise containerize
    contribute control convert convince coordinate correct counsel cover create cultivate curate
    cut debug decommission decrease define deliver demo demonstrate deploy deprecate design
    detect determine develop devise diagnose digitise digitize direct distribute document draft
    drive earn edit educate elevate eliminate embed employ empower enable encourage end enforce
    engage engineer enhance enlarge enlist enrich ensure establish estimate evaluate examine
    execute expand expedite experiment explain expose extend extract facilitate file fill filter
    finalise finalize find fix focus follow forecast formulate foster fund gather generate grow
    guide halve handle harden help hire host identify illustrate implement improve increase
    influence inform initiate inspect inspire install instruct instrument integrate interact
    interpret interview introduce invent investigate issue join keep label launch learn leverage
    liaise lower maintain manage map maximise maximize measure mediate mentor merge migrate
    minimise minimize mobilise mobilize model moderate modernise modernize modify monitor
    motivate move navigate negotiate observe obtain offer onboard operate optimise optimize
    orchestrate organise organize originate outline overhaul oversee own package participate
    partner perform persuade pilot pioneer plan port predict prepare present prevent price
    prioritise prioritize probe process procure produce profile program promote proofread
    propose protect prototype prove provide publish purchase quantify query raise rank reach
    realise realize rebuild receive recommend reconcile record recover recruit redesign redirect
    reduce refactor refer refine reinforce release relocate remodel remove renegotiate
    renew reorganise reorganize repair replace reply report represent reproduce research resolve
    respond restore restructure retire retrain retrieve revamp review revise rework rewrite run
    sample save scan schedule scope screen script secure seed select serve set shape
    share shepherd shorten show shrink simplify simulate slash solve sort source
    spearhead specialise specialize specify speed sponsor staff standardise standardize start
    steer store strategise strategize streamline strengthen structure study submit succeed
    suggest summarise summarize supervise supply support survey sustain synchronise synchronize
    synthesise synthesize tailor take teach tend test tighten trace track trade train transfer
    transform transition translate triage trim troubleshoot tune turn unblock uncover understand
    unify update upgrade use validate verify vet visit volunteer widen win wire work write
""")
_FORMS_OF_VERBS = frozenset(
    separate("""
    arisen became began begun brought built carried cast caught chose chosen composed
    composing crafted crafting done drew driven drove earned forged forging found gained
    gave given grew grown held kept laid leading learnt led made maintained met oversaw
    overseen ramped ramping ran rebuilt rendered rendering rewritten rewrote rose routed
    routing said scaled scaling segmented segmenting sent shipped shipping shown shrank
    shrunk sketched sketches sketching slashed sold spent spoke staged staging stood
    targeted targeting taught took undertook upheld used went won written wrote
""")
)
_OTHER_OPENINGS = frozenset(
    separate("""
    a about across additional after all also although an and another any architecture are as at
    automation availability back backend background based because been before being between both
    but by cloud communication contributions courses coursework cross customer daily data
    databases day design details documentation during each earlier early education either end
    event every examples experience experienced external fluent for former formerly frameworks from
    front frontend full further given had has have he her high highlights his how i if in
    including infrastructure interests internal into is it its key knowledge languages large
    later leadership libraries like low main many member methods migration migrations mobile
    monitoring more most multi my new non notable observability of on once one open operations
    other our over part payment payments performance platforms practices previous previously
    process product production projects public real recent recently relevant reliability
    research responsibilities responsible results security selected self service services
    several she short since skilled skills small software some such systems team technical
    technologies testing tests that the their them then there these they this those three
    through throughout to together tooling tools two under until up user via volunteering was we
    web well were when where whether which while who whose with within working works
""")
)

# How a word that says a no is written, "zero" among them. Only the common ones of the
# languages other than English: where one of theirs is missing, a no can be left out unseen.
NEGATION = (
    r"\b(?:no|not|never|none|nor|neither|nobody|nothing|cannot|without|zero|lack(?:s|ed|ing)?"
    r"|[a-z]+n't"
    r"|kein(?:e|en|em|er|es)?|nicht|ohne|pas|sans|jamais|aucune?|sin|nunca|jamas|ningun[ao]?|nao"
    r"|sem|senza|mai|nessun[ao]?|niet|geen|zonder|inte|utan|ikke|uden|uten|nie|bez"
    r"|\u043d\u0435|\u043d\u0435\u0442|\u0431\u0435\u0437|\u043d\u0438\u043a\u043e\u0433\u0434\u0430"
    r"|\u0644\u0627|\u0628\u062f\u0648\u0646|\u0644\u0645)\b"
    r"|[\u4e0d\u7121\u65e0\u6c92\u6ca1\u672a\u975e]|\u306a\u3044|\u306a\u3057|\u307e\u305b\u3093"
    r"|\uc5c6|\uc54a|\u0e44\u0e21\u0e48"
)

# What a "no" is said with rather than of: "no experience with Rust" is a no to Rust.
EXPERIENCE = r"\b(?:experience|exposure|familiarity|knowledge|skills?|training)\b"
# The ways to say no of what stands before a colon or a dash. "Migration: no downtime" says it
# of the downtime.
NO_EXPERIENCE = (
    r"none\b|never\b|nothing\b|no(?: \w+){0,2} "
    + EXPERIENCE
    + r"|not (?:known|learnt|learned|used|yet)\b"
)

# Words by which a person holds back what they say next: a part in a thing and not the whole,
# or a thing not learnt, won or held yet. "Machine learning" is a subject, and so is any other
# "learning" straight after a word that is not on the list. "A tool that helped merchants" and
# "orders that failed to settle" say nothing of the person, and "support" and "help" are names
# of work too, so those are read only where a person is likely to be meant.
HOLDS_BACK = (
    r"(?<!that )(?<!which )\b(?:helped|assisted|supported)\b"
    r"|\b(?:contribut(?:ed|ing) to|contribut(?:or|ions?)|t(?:ook|aking) part in"
    r"|participat(?:ed|ing) in|shadow(?:ed|ing)|stud(?:ied|ying) (?:for|towards?)|studying"
    r"|appl(?:ied|ying) for|seeking|in progress|pending"
    r"|(?:am|began|currently|now|started|still) learning)\b"
    r"|(?<![a-z][\s-])\blearning\b"
    r"|(?:^|[,:(]|\band\b)\W*(?:tr(?:ied|ying) to|attempt(?:ed|ing)|fail(?:ed|ing) to)\b"
    r"|^\W*(?:objective\b(?!-)|(?:help(?:ing)?|assist(?:ing)?|support(?:ing)?|contribute to"
    r"|participate in|shadow)(?= (?:the|an?|our|its|their|with|in|to|build|run)\b))"
)

# The words of ``HOLDS_BACK`` that tell of help given. Not "contributed to" or "took part in".
HOLDS_BACK_HELP = r"^\W*(?:help|assist|support)"
# How a line may open that says no more than those do: "supported 200 users" is "support for 200
# users", and "helped 70 customers" is "served 70 customers". No "as" may follow, which gives a
# post, as "served 3 years on the board" does. Nor is "worked on" here, which on a team is to be
# one of it.
GIVES_SUPPORT = (
    r"^\W*(?!.*\bas\b)(?:(?:(?:gave|offered|provided) )?(?:assistance|help|support) (?:for|to)\b"
    r"|served\b(?!.* (?:at|for|in|on|under|with)\b))"
)
# What joins two things, or says where one of them is, so that "support for customers and design
# of the gauge" tells of two. "Of" is left out, which only names a thing more closely.
JOINS_TWO = frozenset(
    separate("""
        & + / after along alongside also and at before beside besides beyond by during for from in
        including into nor on or over plus then through to under using via while with within
    """)
)

# The small words of a language that say what a line is written in. English has the first
# list; the second holds those of the other languages that write in the same letters, and
# leaves out the commonest that are English words too, such as "a", "in", "on", "per" and
# "die". Others that are both stay, such as "door", "par" and "van", because a short line may
# have nothing else to tell it by. So "Delivery van logs" is taken for another language, and
# may use only its source's words. "met" is a form of a verb too, so here it counts for neither.
# Off this list it would count for English, in the Dutch "gewerkt met" (worked with).
ENGLISH_WORDS = frozenset(
    separate("""
        after all and are as at before both by for from has have into is its more of our other
        than that the their these this those through to using was were which while who with
    """)
)
WORDS_OF_OTHER_LANGUAGES = frozenset(
    separate("""
        au aux avec chez dans de des du elle est et la le les leur ou par pour sur un une vers
        aber auf bei beim das dem den der ein eine einem einen einer fur im ist mit nach oder und
        uber vom von zu zum zur
        al como con del el en entre las los para por que se sobre su una
        ao aos com da das dos em na nas nos os pela pelo uma
        alla che col dal dalla degli dei della delle di gli il nel nella sono
        aan bij door een het met naar op te uit van voor
        av fra gjennom hos med och og pa som til till ved vid
    """)
)

# Words that any line may share with any other, so that sharing them says nothing.
SAID_ANYWHERE = ENGLISH_WORDS | {
    *separate("a also an be been being each had in it new no not on or use used"),
}


def _root(word: str) -> str:
    """The word without the ending that says when or who: "plan" for "planned"."""
    root = re.sub(r"(?:ing|ed|es|s|e)$", "", word)
    root = re.sub(r"(.)\1$", r"\1", root)  # planned, plan
    return re.sub(r"i$", "y", root)  # supplied, supply


_ROOTS_OF_VERBS = frozenset(map(_root, _VERBS))
_KNOWN_VERBS = frozenset(_VERBS)


def may_open_a_line(word: str) -> bool:
    """Whether the word, in small letters, is known for one that is not a name."""
    return word in _KNOWN_VERBS or may_open_a_part(word) or _is_a_verb(word, endings=("s",))


def may_open_a_part(word: str) -> bool:
    """The same, for a word that opens a part of a line."""
    return word in _OTHER_OPENINGS or is_a_form_of_a_verb(word)


def is_a_form_of_a_verb(word: str) -> bool:
    """Whether it is an English verb as "planned", "planning" and "led" are.

    So it tells English from the languages that borrow a verb as it stands, as "test" or "plan".
    """
    return word in _FORMS_OF_VERBS or _is_a_verb(word, endings=("ed", "ing"))


def _is_a_verb(word: str, endings: tuple[str, ...]) -> bool:
    return word.endswith(endings) and _root(word) in _ROOTS_OF_VERBS
