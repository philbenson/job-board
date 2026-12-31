"""The database tables, as SQLAlchemy models.

The migrations are generated from and checked against these models, so a
table changes here first and then in a new migration.
"""

from datetime import date, datetime
from typing import Any, get_args

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ColumnElement,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    SmallInteger,
    Text,
    UniqueConstraint,
    and_,
    column,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, column_property, mapped_column

from job_board import company_names
from job_board.table_codes import (
    DOCUMENT_KINDS,
    OWN,
    PURPOSES,
    RUN_FAILURES,
    WRITING_KINDS,
    DocumentKind,
    DropKind,
    KeyFailure,
    LinkSource,
    MarkKind,
    ProviderCode,
    ReadState,
    ScoringStop,
    Stage,
    Workplace,
    is_one_of,
)

# The largest ``bigint``, the type of every row's id and of PostgreSQL's ``OFFSET``.
LARGEST_BIGINT = 2**63 - 1

# Derived, not left to the database, so a migration can name the constraint it drops.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_N_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Person(Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    clerk_user_id: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelKey(Base):
    """A person's own key for a model provider, sealed so only the service can open it.

    ``failure`` says why the last request on the key found that it cannot be used:
    nothing is asked on it until a key is saved again, which clears it.
    ``scoring_stopped`` says why a batch of scoring last stopped on the key though it
    still works, for its owner to read. The next batch asks all the same, and the first
    reply clears it, as saving a key does.
    """

    __tablename__ = "model_keys"
    __table_args__ = (
        UniqueConstraint("person_id"),
        CheckConstraint(is_one_of("provider", get_args(ProviderCode)), name="provider_is_known"),
        CheckConstraint(is_one_of("failure", get_args(KeyFailure)), name="failure_is_known"),
        CheckConstraint(
            is_one_of("scoring_stopped", get_args(ScoringStop)),
            name="scoring_stopped_is_known",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(Text)
    sealed_key: Mapped[bytes] = mapped_column(LargeBinary)
    last_four: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(Text)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scoring_stopped: Mapped[str | None] = mapped_column(Text)
    scoring_stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# What stands between words, set aside when two spellings of one job are compared: spaces,
# no-break and zero-width ones included, and punctuation. Left standing are the signs that
# tell two titles apart, such as C++ and C#.
#
# Written out, not as [:punct:] or "not a letter", because those depend on the database's
# locale: under a plain one "not a letter" would empty every title in another alphabet and
# make them all one job.
_BETWEEN_WORDS = (
    r"""[\s!"'()*,\-./:;?\[\\\]^_`{|}~\u00a0\u00ab\u00b7\u00bb\u200b\u2010-\u2027\u2060\ufeff]+"""
)


def _run_together(sql: str) -> str:
    pattern = _BETWEEN_WORDS.replace("'", "''")
    return f"regexp_replace({sql}, '{pattern}', '', 'g')"


def _company(company_name: Any, board: Any) -> ColumnElement[str]:
    return func.coalesce(company_name, board, type_=Text)


# No part can hold the bar that joins them, so words never pass from one part to the next.
_JOB_KEY = " || '|' || ".join(
    (
        _run_together(
            f"regexp_replace(lower({_company(column('company_name'), column('board'))}), "
            f"'{company_names.ENDINGS}', '')"
        ),
        _run_together("lower(title)"),
        _run_together("lower(coalesce(location, ''))"),
    )
)


class Posting(Base):
    """One job post on one board of one source, as the fetcher last read it, or one person's own.

    The fetcher alone writes the postings of the boards, and closes and reopens them: its
    package ``store`` says when. ``last_seen_at`` is when the source last listed one or said
    it was open. They are shared, and say nothing of any person.

    Invariant: a posting of the source ``OWN`` has an owner, ``person_id``, and no other has
    one. It belongs to that person alone and goes with them. So whatever reads this table for
    somebody leaves out what others own, and ``job_board.postings.duplicates`` says which
    postings count for a person.

    ``job_key`` is the same for two postings of one job, on the rule in
    ``job_board.postings.duplicates``. PostgreSQL works it out on every write, so it
    cannot differ from the columns it is made of.
    """

    __tablename__ = "postings"
    __table_args__ = (
        UniqueConstraint("source", "board", "external_id"),
        CheckConstraint(is_one_of("workplace", get_args(Workplace)), name="workplace"),
        CheckConstraint(f"(source = '{OWN}') = (person_id IS NOT NULL)", name="owned_when_own"),
        # A person's own, for their lists and for the deletion of everything of theirs.
        Index(None, "person_id", postgresql_where=text("person_id IS NOT NULL")),
        # A hash index, because its entries are of one size, while an ordinary one refuses
        # a key past about 2,700 bytes, and the board's whole fetch with it.
        #
        # Reading a person's leads compares the postings of one job with each other.
        # Measured at 10,000 open and all rated: 0.2 seconds with 25 to a job, and 20 with
        # 2,000 to a job over two boards.
        Index(None, "job_key", postgresql_using="hash"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    board: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)  # the source's own id, of whatever shape
    title: Mapped[str] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    content_html: Mapped[str | None] = mapped_column(Text)  # the source's HTML, untrusted
    first_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pay_summary: Mapped[str | None] = mapped_column(Text)  # the pay as the source states it
    workplace: Mapped[str | None] = mapped_column(Text)  # null when the source does not say
    # The source's own tag, such as "Senior", which is often wrong: shown to the
    # scoring model as a hint, and never used to filter.
    source_level: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # if it says
    job_key: Mapped[str] = mapped_column(Text, Computed(_JOB_KEY, persisted=True))
    # Whose it is, when it is one person's.
    person_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE")
    )
    # Not stored. ``company_name`` is null when this is only the board's name.
    company: Mapped[str] = column_property(_company(company_name, board))


# The id makes the order total. Named by hand, because the naming convention's name for
# three columns runs past PostgreSQL's 63 characters.
Index(
    "ix_postings_open_newest_published",
    Posting.first_published_at.desc().nulls_last(),
    Posting.first_seen_at.desc(),
    Posting.id.desc(),
    postgresql_where=Posting.closed_at.is_(None),
)


class PostingForm(Base):
    """How much writing a posting's application form asks for, as the fetcher last read it.

    A posting with no row was never asked about: the fetcher asks only a source that
    publishes its forms. Both counts are null when the form is unknown: the source showed
    none, or one that cannot be read. What counts as a written answer is said once, in the
    fetcher's package ``form``. The questions are never kept.

    ``asked_at`` is when the source was last asked, whatever came of it. ``read_for`` is
    the posting's ``source_updated_at`` the form was last read for: a form is read again
    only once its posting has changed.
    """

    __tablename__ = "posting_forms"
    __table_args__ = (
        CheckConstraint(
            "0 <= long_answers AND long_answers <= written_answers", name="long_among_written"
        ),
        CheckConstraint(
            "(written_answers IS NULL) = (long_answers IS NULL)", name="counted_together"
        ),
    )

    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="CASCADE"), primary_key=True
    )
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    written_answers: Mapped[int | None] = mapped_column(SmallInteger)
    long_answers: Mapped[int | None] = mapped_column(SmallInteger)  # of the written ones
    # Not stored, and null when the form is unknown. One short answer, such as how the
    # person heard of the job, can be typed on the spot. A second, or one that asks for a
    # paragraph or a file, has to be thought out.
    quick_apply: Mapped[bool | None] = column_property(
        and_(written_answers <= 1, long_answers == 0)
    )


class FetchRun(Base):
    """One attempt to fetch one board.

    ``empty`` is a fetch that worked and found no posting: a company hiring nobody, or a
    board that has moved away. A source that limits how often it is asked has its attempt
    written as it starts, as failed with ``interrupted``, so a run that is killed still
    counts as having asked.
    """

    __tablename__ = "fetch_runs"
    __table_args__ = (
        CheckConstraint("outcome IN ('succeeded', 'empty', 'failed')", name="outcome"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    board: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)
    postings_seen: Mapped[int] = mapped_column(Integer, server_default="0")
    postings_new: Mapped[int] = mapped_column(Integer, server_default="0")
    postings_closed: Mapped[int] = mapped_column(Integer, server_default="0")
    failure: Mapped[str | None] = mapped_column(Text)  # a short code, never raw error text


# For the state of each pasted link, which asks for the attempts at its board.
Index("ix_fetch_runs_source_board_started_at", FetchRun.source, FetchRun.board, FetchRun.started_at)


class PastedLink(Base):
    """A job a person added by its address: the source, board and posting it names, no more.

    Invariant: at most one live row per person and posting. Removing a link only marks
    its row: the fetcher closes the postings of a board that only removed links name, and
    the cap on links pasted in a day counts them. When the person goes, ``LeftBoard``
    keeps what the fetcher needs.
    """

    __tablename__ = "pasted_links"
    __table_args__ = (
        CheckConstraint(is_one_of("source", get_args(LinkSource)), name="source_is_known"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(Text)
    board: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    pasted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# Named by hand: the naming convention's name would say nothing of the live rows.
Index(
    "uq_pasted_links_live",
    PastedLink.person_id,
    PastedLink.source,
    PastedLink.board,
    PastedLink.external_id,
    unique=True,
    postgresql_where=PastedLink.removed_at.is_(None),
)


class LeftBoard(Base):
    """A board that was named by links of a person who has deleted their data, and the day the
    last of those went. It names no person and no job.

    The fetcher reads a row as one more removed link to the board, so the postings of a
    board that only that person named are still closed once they have gone.

    ``left_at`` is the midnight, in UTC, that ends the day the last of those
    links went, never the moment: that would be one person's alone, and tie the
    boards they had linked together.

    A row is never deleted. If the settings name the board later, the fetcher sees that by
    its own readings of the board since then (``fetch_runs``), as it does for a removed link.
    """

    __tablename__ = "left_boards"

    source: Mapped[str] = mapped_column(Text, primary_key=True)
    board: Mapped[str] = mapped_column(Text, primary_key=True)
    left_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SettingsBoard(Base):
    """A board the fetcher's settings name, so its jobs can reach everybody.

    The jobs of any other board reach only the people with a live link to one of them.
    The fetcher alone writes this table, at each run. A board that the settings have lost,
    which may be a mistake, keeps its row until someone links it.
    """

    __tablename__ = "settings_boards"
    __table_args__ = (CheckConstraint(f"source <> '{OWN}'", name="source_is_not_own"),)

    source: Mapped[str] = mapped_column(Text, primary_key=True)
    board: Mapped[str] = mapped_column(Text, primary_key=True)


class ProfileRow(Base):
    """A person's profile: ``job_board.profiles.profile.Profile``, held whole so that a new
    section needs no migration.
    """

    __tablename__ = "profiles"

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ResumeRow(Base):
    """The text of a person's resume, and what is known of the file it was read from.

    The file is not kept. It is read once, as it is uploaded. A new upload replaces this
    row in place and clears the check of the text. ``text_corrected`` says that the person
    changed or typed some of it. A row from before the text was read has no state, text or
    check.
    """

    __tablename__ = "resumes"
    __table_args__ = (
        CheckConstraint("size_bytes BETWEEN 1 AND 5242880", name="size_bytes"),  # at most 5 MiB
        CheckConstraint(is_one_of("text_state", get_args(ReadState.__value__)), name="text_state"),
        # ``MAX_RESUME_TEXT_LENGTH`` of ``resumes/text_rules.py``: the two change together.
        CheckConstraint("char_length(text) BETWEEN 1 AND 15000", name="text_length"),
        CheckConstraint(
            "text_state NOT IN ('found', 'cut') OR text IS NOT NULL", name="text_when_found"
        ),
        CheckConstraint("text_checked_at IS NULL OR text IS NOT NULL", name="text_when_checked"),
    )

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    # Where an earlier version kept the file. Nothing reads or writes it, and a select
    # leaves it out, so that a later release can drop the column while this one still runs.
    object_key: Mapped[str | None] = mapped_column(Text, deferred=True, deferred_raiseload=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    text_state: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    text_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    text_corrected: Mapped[bool] = mapped_column(Boolean, server_default=false())


class Score(Base):
    """One person's rating of one posting, or a note that the model's reply could not be read.

    It is the person's lock (``job_board.scoring.batch``), and not the unique constraint, that
    keeps a run from paying twice for one rating. An unreadable reply has a row too, and is
    not retried.

    The details after the reason may each be null: a rating made before they were asked
    for has none, and one whose detail could not be used keeps the rest.

    The fetcher reads ``posting_id`` and ``outcome`` too, to ask first for the
    forms of postings somebody has a rating for (``internal/store/forms.go``).
    """

    __tablename__ = "scores"
    __table_args__ = (
        UniqueConstraint("person_id", "posting_id"),
        CheckConstraint("outcome IN ('scored', 'unreadable')", name="outcome"),
        CheckConstraint("score BETWEEN 1 AND 5", name="score_on_the_scale"),
        CheckConstraint(
            "(outcome = 'scored' AND score IS NOT NULL AND reason IS NOT NULL) "
            "OR (outcome <> 'scored' AND score IS NULL AND reason IS NULL)",
            name="rated_exactly_when_scored",
        ),
        CheckConstraint("fit BETWEEN 0 AND 100", name="fit_out_of_100"),
        CheckConstraint(
            "cardinality(matches) <= 5 AND array_position(matches, NULL) IS NULL "
            "AND cardinality(gaps) <= 5 AND array_position(gaps, NULL) IS NULL",
            name="few_matches_and_gaps",
        ),
        CheckConstraint(
            "pay_ask BETWEEN 1 AND 10000000 AND posted_pay_low BETWEEN 1 AND 10000000 "
            "AND posted_pay_high BETWEEN 1 AND 10000000",
            name="pay_within_the_limit",
        ),
        CheckConstraint("posted_pay_low <= posted_pay_high", name="posted_pay_in_order"),
        CheckConstraint(is_one_of("workplace", get_args(Workplace)), name="workplace"),
        CheckConstraint("office_days BETWEEN 1 AND 5", name="office_days_in_a_week"),
        CheckConstraint(
            "outcome = 'scored' OR num_nonnulls(fit, matches, gaps, pay_ask, posted_pay_low, "
            "posted_pay_high, workplace, office_days) = 0",
            name="details_only_when_scored",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="CASCADE")
    )
    outcome: Mapped[str] = mapped_column(Text)
    score: Mapped[int | None] = mapped_column(SmallInteger)
    reason: Mapped[str | None] = mapped_column(Text)
    fit: Mapped[int | None] = mapped_column(SmallInteger)
    matches: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    gaps: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    # Pay is whole US dollars a year: what to ask for, then the range the posting states.
    pay_ask: Mapped[int | None] = mapped_column(Integer)
    posted_pay_low: Mapped[int | None] = mapped_column(Integer)
    posted_pay_high: Mapped[int | None] = mapped_column(Integer)
    workplace: Mapped[str | None] = mapped_column(Text)
    office_days: Mapped[int | None] = mapped_column(SmallInteger)  # a week, as the posting says
    model: Mapped[str] = mapped_column(Text)
    # When its posting was read, and not when the model answered: a change of the posting in
    # between is one that the rating was made without.
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LeadMark(Base):
    """What a person did about one lead: applied for the job, or passed on it.

    ``job_board.postings.duplicates`` says which postings a mark covers. ``lead`` is the
    lead as it stood when they marked it, whatever the posting or the rating says since. That
    of a job they added themselves holds no address (``address_to_keep``).

    Deleting a posting someone marked is an error: code that did would have to decide what
    becomes of their record.
    """

    __tablename__ = "lead_marks"
    __table_args__ = (
        UniqueConstraint("person_id", "posting_id"),
        CheckConstraint(is_one_of("kind", get_args(MarkKind)), name="kind"),
        CheckConstraint("kind = 'passed' OR reason IS NULL", name="reason_only_when_passed"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    posting_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("postings.id"))
    kind: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)  # why they passed, if they said
    lead: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # The moment of the click, whatever day they give: an undo names the mark by it.
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    happened_on: Mapped[date | None] = mapped_column(Date)  # the day it happened, if they gave one


class ApplicationUpdate(Base):
    """Invariant: an update belongs to a mark of kind ``applied``. The table does not check
    it: ``job_board.marks.updates``, which writes them, finds an application first.
    """

    __tablename__ = "application_updates"
    __table_args__ = (
        CheckConstraint(
            is_one_of("stage", get_args(Stage)),
            name="stage",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    mark_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lead_marks.id", ondelete="CASCADE"), index=True
    )
    happened_on: Mapped[date] = mapped_column(Date)
    stage: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LeadStar(Base):
    """A lead a person starred, to stand above their others until they unstar it.

    A star covers its posting's job on every board, as a mark does, so one job can have
    several rows, and unstarring it removes them all. A mark leaves the star as it is, for
    when the mark is taken back. As with a mark, deleting a starred posting is an error.
    """

    __tablename__ = "lead_stars"

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    posting_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("postings.id"), primary_key=True)
    starred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JobNotes(Base):
    """What a person keeps beside a job for themselves: a note, and details that they looked up.

    It covers its posting's job on every board, as a mark and a star do, so one job can have
    several rows, and ``job_board.postings.duplicates`` says which one answers. A row says
    something: one that is emptied goes. Unlike a mark, it goes with its posting.

    What each JSON column holds is a model of ``job_board.job_notes.note``.
    """

    __tablename__ = "job_notes"
    __table_args__ = (
        UniqueConstraint("person_id", "posting_id"),
        CheckConstraint("own_fit BETWEEN 1 AND 5", name="own_fit_on_the_scale"),
        CheckConstraint(
            "pay_to_ask BETWEEN 1 AND 10000000 AND pay_asked BETWEEN 1 AND 10000000 "
            "AND posted_pay_low BETWEEN 1 AND 10000000 "
            "AND posted_pay_high BETWEEN 1 AND 10000000",
            name="pay_within_the_limit",
        ),
        CheckConstraint("posted_pay_low <= posted_pay_high", name="posted_pay_in_order"),
        CheckConstraint("office_days BETWEEN 1 AND 5", name="office_days_in_a_week"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="CASCADE")
    )
    note: Mapped[str | None] = mapped_column(Text)
    own_fit: Mapped[int | None] = mapped_column(SmallInteger)
    still_weighing: Mapped[str | None] = mapped_column(Text)  # why; null when they are not
    # Pay is whole US dollars a year, as in a rating.
    pay_to_ask: Mapped[int | None] = mapped_column(Integer)
    pay_asked: Mapped[int | None] = mapped_column(Integer)  # in the end
    posted_pay_low: Mapped[int | None] = mapped_column(Integer)
    posted_pay_high: Mapped[int | None] = mapped_column(Integer)
    office_days: Mapped[int | None] = mapped_column(SmallInteger)  # a week
    must_move: Mapped[bool | None] = mapped_column(Boolean)
    agency: Mapped[str | None] = mapped_column(Text)
    technologies: Mapped[str | None] = mapped_column(Text)
    workplace_rating: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    application_form: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    further_links: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))


class JobDocument(Base):
    """A text of the person's own that they keep beside a job, such as the letter they sent.

    It covers its posting's job on every board and goes with its posting, as a note does. A brief
    and a tailored resume, which the app writes, are rows of ``LeadWriting``: nothing written
    there touches these.
    """

    __tablename__ = "job_documents"
    __table_args__ = (
        CheckConstraint(is_one_of("kind", DOCUMENT_KINDS), name="kind"),
        Index(None, "person_id", "posting_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="CASCADE")
    )
    kind: Mapped[DocumentKind] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    about: Mapped[str | None] = mapped_column(Text)  # what it is and how it stands
    written_on: Mapped[date | None] = mapped_column(Date)
    text: Mapped[str] = mapped_column(Text)


class LeadWeightsRow(Base):
    """How much each part of a lead's rank counts for one person, once they have changed it.

    A person with no row has the defaults of ``job_board.leads.weights``.
    """

    __tablename__ = "lead_weights"
    __table_args__ = (
        CheckConstraint(
            "fit BETWEEN 0 AND 100 AND newness BETWEEN 0 AND 100 "
            "AND pay BETWEEN 0 AND 100 AND place BETWEEN 0 AND 100",
            name="each_from_0_to_100",
        ),
        # The rank divides by their sum.
        CheckConstraint("fit + newness + pay + place > 0", name="not_all_zero"),
    )

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    fit: Mapped[int] = mapped_column(SmallInteger)
    newness: Mapped[int] = mapped_column(SmallInteger)
    pay: Mapped[int] = mapped_column(SmallInteger)
    place: Mapped[int] = mapped_column(SmallInteger)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FilterWordsRow(Base):
    """The words a person has ruled out of a job title, in the order they listed them."""

    __tablename__ = "filter_words"

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    words: Mapped[list[str]] = mapped_column(ARRAY(Text))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UnratedRequest(Base):
    """A request for a person's rating of a posting that brought none but may be billed, and why.

    ``posting_waits`` says that the fault may be the posting's own, so that it is
    not asked about again for a day. A posting whose text could not be made for a request
    waits by such a row too. The reasons are the words of the batch's log.

    A request whose rating or unreadable reply is in ``scores`` has no row here, since
    both are counted, unless the connection was lost as the rating was written. One
    refused before the model started on it has no row in either table.

    Invariant: ``job_board.postings.unrated_requests`` alone writes here, and deletes
    what is more than a day old.
    """

    __tablename__ = "unrated_requests"
    __table_args__ = (Index("ix_unrated_requests_person_id_asked_at", "person_id", "asked_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="CASCADE")
    )
    reason: Mapped[str] = mapped_column(Text)
    posting_waits: Mapped[bool] = mapped_column(Boolean)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DroppedPosting(Base):
    """An open posting kept from the model for one person, and the word that did it.

    Invariant: after each selection the person's rows are exactly the postings
    still to be rated, inside their search, that the checks drop, so one the checks let back
    has no row and can be rated. A posting they pasted the link of has none, and neither
    have its twins. A job on several boards can have a row for each.
    """

    __tablename__ = "dropped_postings"
    __table_args__ = (
        CheckConstraint(is_one_of("kind", get_args(DropKind.__value__)), name="kind"),
    )

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(Text)
    word: Mapped[str] = mapped_column(Text)
    dropped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelUsage(Base):
    """What the requests on a person's own model key came to in one day, by purpose and model.

    Counts alone: nothing here says which posting was rated or what was said. The model is
    the one the code asked for, not the name a reply gives itself.

    Invariant: each token of a request is in one of the three counts of what was read, and
    each of its reply in ``output_tokens``, since each of the four has a price of its own.
    ``job_board.usage.counting`` alone writes here.
    """

    __tablename__ = "model_usage"
    __table_args__ = (
        CheckConstraint(is_one_of("purpose", PURPOSES), name="purpose_is_known"),
        CheckConstraint(
            "calls >= 0 AND input_tokens >= 0 AND cache_read_tokens >= 0 "
            "AND cache_write_tokens >= 0 AND output_tokens >= 0",
            name="none_negative",
        ),
    )

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)  # in UTC
    purpose: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    calls: Mapped[int] = mapped_column(BigInteger)  # those whose reply reported its tokens
    # Neither read from the cache nor written to it: what is at the full price.
    input_tokens: Mapped[int] = mapped_column(BigInteger)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger)
    output_tokens: Mapped[int] = mapped_column(BigInteger)


class LeadQuestion(Base):
    """One question a person asked about their own leads, and how it ended.

    Invariant: the words of a question and its answer are kept only while it is the
    person's last one. Asking the next empties both, and deletes the rows more than a day
    old: until then the day's limit counts them.

    An unfinished row is a run still going, or one that is over and never said so: its age
    says which (``job_board.model_runs.asking``).
    """

    __tablename__ = "lead_questions"
    __table_args__ = (
        CheckConstraint(is_one_of("failure", RUN_FAILURES), name="failure_is_known"),
        CheckConstraint(
            "num_nonnulls(answer, failure) = 0 "
            "OR (finished_at IS NOT NULL AND num_nonnulls(answer, failure) = 1)",
            name="ends_once",
        ),
        Index("ix_lead_questions_person_id_asked_at", "person_id", "asked_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    question: Mapped[str | None] = mapped_column(Text)
    # The parts of the answer in order, each words or a lead as it stood when the question
    # was answered.
    answer: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    about_posting_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("postings.id", ondelete="SET NULL")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(Text)


class LeadWriting(Base):
    """One thing a person asked a model to write about one of their leads, and how it ended.

    Invariant: at most one document of a kind for a person and job, the last one
    written, on whichever board it was asked for. Finishing the next empties it, and
    one that fails leaves it. Every other row holds none and is kept for the day's limit,
    which counts it. One a day old goes when another of its kind is asked for.

    An unfinished row is a run still going, or one that is over and never said so: its age
    says which (``job_board.model_runs.asking``). As with a mark, deleting a posting
    someone has a document about is an error.
    """

    __tablename__ = "lead_writings"
    __table_args__ = (
        CheckConstraint(is_one_of("kind", WRITING_KINDS), name="kind_is_known"),
        CheckConstraint(is_one_of("failure", RUN_FAILURES), name="failure_is_known"),
        CheckConstraint(
            "num_nonnulls(document, failure) = 0 "
            "OR (finished_at IS NOT NULL AND num_nonnulls(document, failure) = 1)",
            name="ends_once",
        ),
        Index("ix_lead_writings_person_id_kind_asked_at", "person_id", "kind", "asked_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    person_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("people.id", ondelete="CASCADE"))
    posting_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("postings.id"))
    kind: Mapped[str] = mapped_column(Text)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(Text)
    document: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class InterviewRow(Base):
    """A person's onboarding interview: its thread in the saver's tables, and the run holding it.

    Invariant: one run at a time. A run holds the interview by its claim, ``run_id`` and
    ``running_since``, renewed around each model call; a claim gone stale may be taken
    over. Deleting the row deletes every step the saver kept of it.
    """

    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint("(run_id IS NULL) = (running_since IS NULL)", name="claim_whole"),
        CheckConstraint(is_one_of("failure", RUN_FAILURES), name="failure_is_known"),
    )

    person_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    thread_id: Mapped[str] = mapped_column(Text, unique=True)  # the saver's key, a random UUID
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    run_id: Mapped[str | None] = mapped_column(Text)
    running_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(Text)


# The checkpoint saver's tables, as its own setup would leave them after its
# migration 9: the same columns, keys and thread_id indexes, under the saver's
# names. The migrations make them and the service never runs that setup;
# tests/interview/test_checkpoint_tables.py fails when a saver upgrade changes them.


class CheckpointMigration(Base):
    """The saver's own migrations that these tables already hold, so its setup would add none."""

    __tablename__ = "checkpoint_migrations"
    __table_args__ = (PrimaryKeyConstraint("v", name="checkpoint_migrations_pkey"),)

    v: Mapped[int] = mapped_column(Integer, autoincrement=False)


class Checkpoint(Base):
    """One saved step of a thread: the state's channel versions, its blobs stored apart."""

    __tablename__ = "checkpoints"
    __table_args__ = (
        PrimaryKeyConstraint(
            "thread_id", "checkpoint_ns", "checkpoint_id", name="checkpoints_pkey"
        ),
        Index("checkpoints_thread_id_idx", "thread_id"),
    )

    thread_id: Mapped[str] = mapped_column(
        Text, ForeignKey("interviews.thread_id", ondelete="CASCADE")
    )
    checkpoint_ns: Mapped[str] = mapped_column(Text, server_default=text("''"))
    checkpoint_id: Mapped[str] = mapped_column(Text)
    parent_checkpoint_id: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str | None] = mapped_column(Text)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # The attribute cannot be called metadata, which the declarative base keeps for itself.
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )


class CheckpointBlob(Base):
    """One channel's value at one version, shared by every step that did not change it."""

    __tablename__ = "checkpoint_blobs"
    __table_args__ = (
        PrimaryKeyConstraint(
            "thread_id", "checkpoint_ns", "channel", "version", name="checkpoint_blobs_pkey"
        ),
        Index("checkpoint_blobs_thread_id_idx", "thread_id"),
    )

    thread_id: Mapped[str] = mapped_column(
        Text, ForeignKey("interviews.thread_id", ondelete="CASCADE")
    )
    checkpoint_ns: Mapped[str] = mapped_column(Text, server_default=text("''"))
    channel: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    blob: Mapped[bytes | None] = mapped_column(LargeBinary)


class CheckpointWrite(Base):
    """A write a task made toward the next step, kept so a resumed step need not repeat it."""

    __tablename__ = "checkpoint_writes"
    __table_args__ = (
        PrimaryKeyConstraint(
            "thread_id",
            "checkpoint_ns",
            "checkpoint_id",
            "task_id",
            "idx",
            name="checkpoint_writes_pkey",
        ),
        Index("checkpoint_writes_thread_id_idx", "thread_id"),
    )

    thread_id: Mapped[str] = mapped_column(
        Text, ForeignKey("interviews.thread_id", ondelete="CASCADE")
    )
    checkpoint_ns: Mapped[str] = mapped_column(Text, server_default=text("''"))
    checkpoint_id: Mapped[str] = mapped_column(Text)
    task_id: Mapped[str] = mapped_column(Text)
    idx: Mapped[int] = mapped_column(Integer, autoincrement=False)
    channel: Mapped[str] = mapped_column(Text)
    type: Mapped[str | None] = mapped_column(Text)
    blob: Mapped[bytes] = mapped_column(LargeBinary)
    task_path: Mapped[str] = mapped_column(Text, server_default=text("''"))
