import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from repository_paths import BACKEND
from schema_catalog import Catalog, catalog, differences
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from table_rows import new_saved_person, run

ALEMBIC_INI = BACKEND / "alembic.ini"
HEAD_TABLES = [
    "alembic_version",
    "application_updates",
    "checkpoint_blobs",
    "checkpoint_migrations",
    "checkpoint_writes",
    "checkpoints",
    "dropped_postings",
    "fetch_runs",
    "filter_words",
    "interviews",
    "job_documents",
    "job_notes",
    "lead_marks",
    "lead_questions",
    "lead_stars",
    "lead_weights",
    "lead_writings",
    "left_boards",
    "model_keys",
    "model_usage",
    "pasted_links",
    "people",
    "posting_forms",
    "postings",
    "profiles",
    "resumes",
    "scores",
    "settings_boards",
    "unrated_requests",
]
# The key, unique and check constraints of the fetcher's tables, in name order. Each name is made by
# the models' naming convention.
FETCHER_CONSTRAINTS = [
    "ck_fetch_runs_outcome",
    "ck_posting_forms_counted_together",
    "ck_posting_forms_long_among_written",
    "ck_postings_owned_when_own",
    "ck_postings_workplace",
    "pk_fetch_runs",
    "pk_posting_forms",
    "pk_postings",
    "uq_postings_source_board_external_id",
]
# Undated postings come after every dated one. First sight and then the id break ties, so the order
# is total and stable.
OPEN_POSTINGS_INDEX = (
    "CREATE INDEX ix_postings_open_newest_published ON public.postings USING btree "
    "(first_published_at DESC NULLS LAST, first_seen_at DESC, id DESC) WHERE (closed_at IS NULL)"
)
# A hash index, because its entries are of one size, while an ordinary one refuses a key past about
# 2,700 bytes.
JOB_KEY_INDEX = "CREATE INDEX ix_postings_job_key ON public.postings USING hash (job_key)"
# Of the rows with an owner alone, which are few beside the rest.
OWNER_INDEX = (
    "CREATE INDEX ix_postings_person_id ON public.postings USING btree (person_id) "
    "WHERE (person_id IS NOT NULL)"
)
POSTINGS_MAY_HAVE_AN_OWNER = "c4b71e0d92f6"
EVERY_POSTING_WAS_CHECKED = "e83d5a16c7b4"


def query(database_url: str, sql: str) -> list[str]:
    engine = create_engine(database_url)
    with engine.connect() as connection:
        result = list(connection.execute(text(sql)).scalars())
    engine.dispose()
    return result


def recorded_revisions(database_url: str) -> list[str]:
    return query(database_url, "SELECT version_num FROM alembic_version")


def public_tables(database_url: str) -> list[str]:
    return query(
        database_url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"
    )


def postings_indexes(database_url: str) -> list[str]:
    return query(
        database_url,
        "SELECT indexdef FROM pg_indexes WHERE tablename = 'postings' "
        "AND indexname NOT IN ('pk_postings', 'uq_postings_source_board_external_id') "
        "ORDER BY indexname",
    )


def fetcher_constraints(database_url: str) -> list[str]:
    # PostgreSQL also lists each NOT NULL as a constraint; those are left out.
    return query(
        database_url,
        "SELECT conname FROM pg_constraint "
        "WHERE conrelid IN "
        "('postings'::regclass, 'fetch_runs'::regclass, 'posting_forms'::regclass) "
        "AND contype IN ('p', 'u', 'c') ORDER BY 1",
    )


def test_upgrades_to_head_back_to_base_and_to_head_again(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    head = ScriptDirectory.from_config(config).get_current_head()
    assert head is not None

    command.upgrade(config, "head")
    assert recorded_revisions(database_url) == [head]
    assert public_tables(database_url) == HEAD_TABLES

    # Nothing is left behind at base for a second upgrade to trip over.
    command.downgrade(config, "base")
    assert recorded_revisions(database_url) == []
    assert public_tables(database_url) == ["alembic_version"]

    command.upgrade(config, "head")
    assert recorded_revisions(database_url) == [head]
    assert public_tables(database_url) == HEAD_TABLES
    assert postings_indexes(database_url) == [JOB_KEY_INDEX, OPEN_POSTINGS_INDEX, OWNER_INDEX]
    assert fetcher_constraints(database_url) == FETCHER_CONSTRAINTS


def test_each_way_down_puts_the_schema_back_as_it_was_before_the_way_up(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One revision at a time, on tables with no rows, and the schema alone."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    newest_first = [one.revision for one in ScriptDirectory.from_config(config).walk_revisions()]
    before: dict[str, Catalog] = {}
    for revision in reversed(newest_first):
        before[revision] = catalog(database_url)
        command.upgrade(config, revision)

    for revision in newest_first:
        command.downgrade(config, "-1")
        found = differences(before=before[revision], after=catalog(database_url))
        assert not found, "\n".join([f"going back from {revision}", *found])


def test_the_models_match_the_migrations_at_head(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "head")
    # Raises when autogenerate would write anything: a model changed without
    # its migration, or a migration without its model.
    command.check(config)


def test_going_back_drops_the_counts_of_questions_and_keeps_the_others(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "e40dcd8bcb97")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "WITH person AS (INSERT INTO people (clerk_user_id) VALUES ('user_1') RETURNING id)"
                " INSERT INTO model_usage (person_id, day, purpose, model, calls, input_tokens, "
                "cache_read_tokens, cache_write_tokens, output_tokens) "
                "SELECT id, '2026-12-01', purpose, 'a-model', 1, 2, 3, 4, 5 "
                "FROM person, unnest(ARRAY['scoring', 'interview', 'questions']) AS purpose"
            )
        )
    engine.dispose()

    command.downgrade(config, "40d0384a9d82")

    kept = query(database_url, "SELECT purpose FROM model_usage ORDER BY 1")
    assert kept == ["interview", "scoring"]


def test_going_back_drops_the_counts_of_briefs_and_keeps_the_others(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "b7d3f0a6914e")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "WITH person AS (INSERT INTO people (clerk_user_id) VALUES ('user_2') RETURNING id)"
                " INSERT INTO model_usage (person_id, day, purpose, model, calls, input_tokens, "
                "cache_read_tokens, cache_write_tokens, output_tokens) "
                "SELECT id, '2026-12-01', purpose, 'a-model', 1, 2, 3, 4, 5 "
                "FROM person, unnest(ARRAY['scoring', 'interview', 'questions', 'briefs']) "
                "AS purpose"
            )
        )
    engine.dispose()

    command.downgrade(config, "c1d8a57e02b4")

    kept = query(database_url, "SELECT purpose FROM model_usage ORDER BY 1")
    assert kept == ["interview", "questions", "scoring"]


def test_going_back_drops_the_tailored_resumes_and_their_counts_and_keeps_the_briefs(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "a4c81e5b907d")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "WITH person AS (INSERT INTO people (clerk_user_id) VALUES ('user_3') "
                "RETURNING id), posting AS (INSERT INTO postings (source, board, external_id, "
                "title, url, source_updated_at, first_seen_at, last_seen_at) VALUES ('greenhouse', "
                "'quillfeather', 'going-back', 'Engineer', 'https://boards.example.com/1', now(), "
                "now(), now()) RETURNING id), written AS (INSERT INTO lead_writings (person_id, "
                "posting_id, kind, finished_at, document) SELECT person.id, posting.id, kind, "
                "now(), '{}' FROM person, posting, unnest(ARRAY['brief', 'resume']) AS kind)"
                " INSERT INTO model_usage (person_id, day, purpose, model, calls, input_tokens, "
                "cache_read_tokens, cache_write_tokens, output_tokens) "
                "SELECT id, '2026-12-01', purpose, 'a-model', 1, 2, 3, 4, 5 "
                "FROM person, unnest(ARRAY['briefs', 'resumes']) AS purpose"
            )
        )
    engine.dispose()

    command.downgrade(config, "4b7f0c92d6e1")

    assert query(database_url, "SELECT purpose FROM model_usage") == ["briefs"]
    assert query(database_url, "SELECT kind FROM lead_writings") == ["brief"]


def test_going_back_reads_an_interview_whose_key_went_as_interrupted(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "c1d8a57e02b4")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "WITH failed AS (SELECT * FROM unnest(ARRAY['key-gone', 'rejected']) AS failure), "
                "person AS (INSERT INTO people (clerk_user_id) SELECT failure FROM failed "
                "RETURNING id, clerk_user_id) INSERT INTO interviews (person_id, thread_id, "
                "failure) SELECT id, clerk_user_id, clerk_user_id FROM person"
            )
        )
    engine.dispose()

    command.downgrade(config, "8ebf3873784b")

    kept = query(database_url, "SELECT thread_id || ' ' || failure FROM interviews ORDER BY 1")
    assert kept == ["key-gone interrupted", "rejected rejected"]


def test_going_back_to_one_provider_drops_the_others_keys_and_names_their_failures_as_it_can(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version before can open no key of theirs, and has no names for two of the failures."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "4b7f0c92d6e1")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "WITH had AS (SELECT * FROM (VALUES ('anthropic', 'key-gone'), "
                "('openai', 'country-refused'), ('google', 'billing-or-country')) "
                "AS had (provider, failure)), "
                "person AS (INSERT INTO people (clerk_user_id) SELECT provider FROM had "
                "RETURNING id, clerk_user_id), "
                "failed AS (SELECT * FROM person JOIN had ON provider = clerk_user_id), "
                "key AS (INSERT INTO model_keys (person_id, provider, sealed_key, last_four, "
                "checked_at) SELECT id, provider, 'sealed', 'abcd', now() FROM failed), "
                "interview AS (INSERT INTO interviews (person_id, thread_id, failure) "
                "SELECT id, provider, failure FROM failed), "
                "question AS (INSERT INTO lead_questions (person_id, question, failure, "
                "finished_at) SELECT id, provider, failure, now() FROM failed), "
                "posting AS (INSERT INTO postings (source, board, external_id, title, url, "
                "source_updated_at, first_seen_at, last_seen_at) VALUES ('greenhouse', "
                "'quillfeather', '1', 'Harbour Engineer', 'https://boards.example.com/1', now(), "
                "now(), now()) RETURNING id) "
                "INSERT INTO lead_writings (person_id, posting_id, kind, failure, finished_at) "
                "SELECT failed.id, posting.id, 'brief', failure, now() FROM failed, posting"
            )
        )
    engine.dispose()

    command.downgrade(config, "5e92c4d81f3a")

    assert query(database_url, "SELECT provider FROM model_keys") == ["anthropic"]
    kept = ["anthropic key-gone", "google refused", "openai refused"]
    interviews = "SELECT thread_id || ' ' || failure FROM interviews ORDER BY 1"
    assert query(database_url, interviews) == kept
    questions = "SELECT question || ' ' || failure FROM lead_questions ORDER BY 1"
    assert query(database_url, questions) == kept
    writings = (
        "SELECT clerk_user_id || ' ' || failure FROM lead_writings "
        "JOIN people ON people.id = person_id ORDER BY 1"
    )
    assert query(database_url, writings) == kept


def test_the_pace_is_taken_out_of_each_profile_and_the_rest_stays_as_it_was(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "a4c81e5b907d")
    pace, pay = '"pace": {"leads_per_day": 5}', '"pay": {"floor_usd": 1, "ask_usd": 2}'
    # A pace inside another section, or of someone's own words, is not the section.
    rules = '"own_rules": {"rules": ["pace"], "pace": 1}'
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "WITH had AS (SELECT * FROM (VALUES ('both', :both), ('neither', :neither), "
                "('only', :only)) AS had (name, document)), "
                "person AS (INSERT INTO people (clerk_user_id) SELECT name FROM had "
                "RETURNING id, clerk_user_id) "
                "INSERT INTO profiles (person_id, document, updated_at) "
                "SELECT id, CAST(document AS jsonb), '2026-12-01T09:00:00Z' "
                "FROM person JOIN had ON name = clerk_user_id"
            ),
            {
                "both": f"{{{pay}, {pace}, {rules}}}",
                "neither": f"{{{pay}, {rules}}}",
                "only": f"{{{pace}}}",
            },
        )
    engine.dispose()
    stored = (
        "SELECT jsonb_build_array(clerk_user_id, document, "
        "updated_at = '2026-12-01T09:00:00Z') FROM profiles "
        "JOIN people ON people.id = person_id ORDER BY clerk_user_id"
    )
    rest = {"pay": {"floor_usd": 1, "ask_usd": 2}, "own_rules": {"rules": ["pace"], "pace": 1}}
    without_it: list[object] = [["both", rest, True], ["neither", rest, True], ["only", {}, True]]

    command.upgrade(config, "d2f6b8c41a97")
    assert query(database_url, stored) == without_it

    command.downgrade(config, "a4c81e5b907d")
    assert query(database_url, stored) == without_it


# Boards by the days since the first run: their own first and last run, and the day
# a link to them was pasted, removed, or deleted with its person's data.
SEEDED_FROM = """
WITH had (board, first_run, last_run, pasted, removed, deleted) AS (VALUES
    ('never-linked', 1, 20, NULL, NULL, NULL),
    ('never-linked-and-empty', 20, 20, NULL, NULL, NULL),
    ('linked-later', 1, 20, 10, NULL, NULL),
    ('linked-and-taken-back', 1, 20, 10, 12, NULL),
    ('read-long-after-its-link-went', 12, 20, 11, 13, NULL),
    ('read-long-after-its-person-went', 12, 20, NULL, NULL, 14),
    ('link-alone', 10, 20, 10, NULL, NULL),
    ('link-alone-taken-back', 11, 13, 11, 13, NULL),
    ('link-alone-person-gone', 11, 13, NULL, NULL, 14),
    ('person-gone-and-linked-again', 11, 20, 18, NULL, 14)
), days AS (
    SELECT *, timestamptz '2026-12-01 09:00Z' AS start FROM had
), person AS (
    INSERT INTO people (clerk_user_id) VALUES ('user_linker') RETURNING id
), posted AS (
    INSERT INTO postings (source, board, external_id, title, url, first_seen_at, last_seen_at)
    SELECT 'lever', board, '1', 'Harbour Engineer', 'https://boards.example.com/1', start, start
    FROM days WHERE board <> 'never-linked-and-empty'
), run AS (
    INSERT INTO fetch_runs (source, board, started_at, finished_at, outcome)
    SELECT 'lever', board, at, at, 'succeeded'
    FROM days, LATERAL (SELECT start + make_interval(days => day) AS at
                        FROM unnest(ARRAY[first_run, last_run]) AS day) AS run
), gone AS (
    INSERT INTO left_boards (source, board, left_at)
    SELECT 'lever', board, start + make_interval(days => deleted) FROM days
    WHERE deleted IS NOT NULL
)
INSERT INTO pasted_links (person_id, source, board, external_id, pasted_at, removed_at)
SELECT person.id, 'lever', board, '1', start + make_interval(days => pasted, mins => -5),
       start + make_interval(days => removed)
FROM days, person WHERE pasted IS NOT NULL
"""


def test_the_settings_boards_start_as_each_board_that_links_alone_did_not_bring_in(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "b60c2e7d1f94")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text(SEEDED_FROM))
    engine.dispose()

    command.upgrade(config, "e17a94c3d5b2")

    assert query(database_url, "SELECT board FROM settings_boards ORDER BY board") == [
        "linked-and-taken-back",
        "linked-later",
        "never-linked",
        "never-linked-and-empty",
        "read-long-after-its-link-went",
        "read-long-after-its-person-went",
    ]


def test_going_back_puts_the_constraint_on_a_person_and_a_provider_again(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    unique = (
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'model_keys'::regclass AND contype = 'u' ORDER BY 1"
    )

    command.upgrade(config, "8c3e5a90f2b7")
    assert query(database_url, unique) == ["UNIQUE (person_id)"]

    command.downgrade(config, "d2f6b8c41a97")
    assert query(database_url, unique) == ["UNIQUE (person_id)", "UNIQUE (person_id, provider)"]


def test_a_migration_that_cannot_have_its_table_gives_up_and_changes_nothing(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "d2f6b8c41a97")
    engine = create_engine(database_url)
    with engine.connect() as reader:
        # Ends the read below, so that a migration that waits with no limit fails
        # this test and does not hang it.
        reader.execute(text("SET idle_in_transaction_session_timeout = '15s'"))
        reader.execute(text("SELECT count(*) FROM model_keys"))

        with pytest.raises(OperationalError, match="SQLSTATE 55P03"):  # no lock in time
            command.upgrade(config, "8c3e5a90f2b7")
        assert reader.scalar(text("SELECT count(*) FROM model_keys")) == 0
    engine.dispose()

    assert recorded_revisions(database_url) == ["d2f6b8c41a97"]


def test_going_back_names_a_file_for_each_resume_that_has_none(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "b60c2e7d1f94")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        people = connection.execute(
            text("INSERT INTO people (clerk_user_id) VALUES ('user_a'), ('user_b') RETURNING id")
        ).scalars()
        kept, unnamed = people
        connection.execute(
            text(
                "INSERT INTO resumes (person_id, object_key, size_bytes) "
                "VALUES (:kept, 'resumes/a.pdf', 9), (:unnamed, NULL, 9)"
            ),
            {"kept": kept, "unnamed": unnamed},
        )
    engine.dispose()

    command.downgrade(config, "8c3e5a90f2b7")

    # The earlier version works the same name out for itself, and asks a store to drop it.
    assert query(database_url, "SELECT object_key FROM resumes ORDER BY person_id") == [
        "resumes/a.pdf",
        f"resumes/{unnamed}.pdf",
    ]
    assert query(
        database_url,
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_name = 'resumes' AND column_name = 'object_key'",
    ) == ["NO"]


def test_a_text_checked_before_corrections_were_kept_counts_as_corrected(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, "c8d15f7a30b9")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        checked, unchecked = connection.execute(
            text("INSERT INTO people (clerk_user_id) VALUES ('user_a'), ('user_b') RETURNING id")
        ).scalars()
        connection.execute(
            text(
                "INSERT INTO resumes (person_id, size_bytes, text_state, text, text_checked_at) "
                "VALUES (:checked, 9, 'found', 'As saved', now()), "
                "(:unchecked, 9, 'found', 'As read', NULL)"
            ),
            {"checked": checked, "unchecked": unchecked},
        )
    engine.dispose()

    command.upgrade(config, "head")

    corrected = query(database_url, "SELECT text FROM resumes WHERE text_corrected")
    assert corrected == ["As saved"]


def test_the_postings_kept_are_checked_while_others_read_them(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check reads every row, so it must not hold a lock that shuts readers out."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, POSTINGS_MAY_HAVE_AN_OWNER)
    not_checked = "SELECT conname FROM pg_constraint WHERE NOT convalidated ORDER BY 1"
    assert query(database_url, not_checked) == [
        "ck_postings_owned_when_own",
        "fk_postings_person_id_people",
    ]
    engine = create_engine(database_url)
    with engine.connect() as reader:
        # Ends the read below, so that a migration that waits with no limit fails
        # this test and does not hang it.
        reader.execute(text("SET idle_in_transaction_session_timeout = '15s'"))
        reader.execute(text("SELECT count(*) FROM postings"))

        command.upgrade(config, EVERY_POSTING_WAS_CHECKED)
        assert reader.scalar(text("SELECT count(*) FROM postings")) == 0
    engine.dispose()

    assert query(database_url, not_checked) == []


def test_a_check_of_the_postings_that_gave_up_can_be_run_again(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It gives up in the middle, outside of any transaction, so a part of it stays done."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, POSTINGS_MAY_HAVE_AN_OWNER)
    engine = create_engine(database_url)
    with engine.connect() as writer:
        writer.execute(text("SET idle_in_transaction_session_timeout = '15s'"))
        writer.execute(text("DELETE FROM postings"))

        with pytest.raises(OperationalError, match="SQLSTATE 55P03"):  # no lock in time
            command.upgrade(config, EVERY_POSTING_WAS_CHECKED)
        assert recorded_revisions(database_url) == [POSTINGS_MAY_HAVE_AN_OWNER]
    engine.dispose()

    command.upgrade(config, EVERY_POSTING_WAS_CHECKED)

    assert recorded_revisions(database_url) == [EVERY_POSTING_WAS_CHECKED]
    assert OWNER_INDEX in postings_indexes(database_url)
    unusable = "SELECT indexrelid::regclass::text FROM pg_index WHERE NOT indisvalid"
    assert query(database_url, unusable) == []


def test_going_back_drops_the_postings_with_an_owner_and_what_stands_on_them(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    command.upgrade(config, POSTINGS_MAY_HAVE_AN_OWNER)
    person = new_saved_person(database_url)
    for source, owner in (("own", person), ("lever", None)):
        run(
            database_url,
            "WITH posting AS (INSERT INTO postings (person_id, source, board, external_id, title, "
            "url, first_seen_at, last_seen_at) VALUES (:owner, :source, '', '1', :source, '', "
            "now(), now()) RETURNING id), "
            "star AS (INSERT INTO lead_stars (person_id, posting_id) "
            "SELECT :person, id FROM posting), "
            "writing AS (INSERT INTO lead_writings (person_id, posting_id, kind) "
            "SELECT :person, id, 'brief' FROM posting), "
            "mark AS (INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
            "SELECT :person, id, 'applied', '{}' FROM posting RETURNING id) "
            "INSERT INTO application_updates (mark_id, happened_on, stage) "
            "SELECT id, '2026-12-01', 'heard-back' FROM mark",
            source=source,
            owner=owner,
            person=person,
        )

    command.downgrade(config, "a4e7c20b95d3")

    assert query(database_url, "SELECT source FROM postings") == ["lever"]
    for table in ("lead_stars", "lead_writings", "lead_marks", "application_updates"):
        assert query(database_url, f"SELECT count(*)::text FROM {table}") == ["1"], table
