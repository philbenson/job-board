"""A row for a person in every table of theirs, and every row that the database holds."""

from typing import Any

from resume_service import Someone
from sqlalchemy import create_engine, text
from table_rows import run

# PostgreSQL's own schemas, those of temporary tables among them.
NOT_ITS_OWN_SCHEMA = "nspname <> 'information_schema' AND nspname !~ '^pg_'"


def columns_of(database_url: str) -> dict[str, set[str]]:
    """Every table and materialized view, whatever its schema, with its columns.

    A name is written as a statement would write it: quoted where it must be, and
    after its schema's where that is not ``public``.
    """
    rows = run(
        database_url,
        "SELECT pg_class.oid::regclass::text AS name, ARRAY(SELECT attname::text FROM pg_attribute"
        " WHERE attrelid = pg_class.oid AND attnum > 0 AND NOT attisdropped) AS columns "
        "FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace "
        f"WHERE relkind IN ('r', 'p', 'm') AND {NOT_ITS_OWN_SCHEMA}",
    )
    return {row.name: set(row.columns) for row in rows}


# A row for each table of a person's, in an order that lets each use what the ones
# above it gave back. :tag is the person's own and stands in what they wrote. What is
# about a :posting is planted twice: on a shared one, and on one of the person's own.
PLANTS = {
    "people": "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id AS person",
    "postings": (
        "INSERT INTO postings (person_id, source, board, external_id, title, company_name, url, "
        "first_seen_at, last_seen_at) VALUES (:person, 'own', '', :tag, 'Harbour Engineer', "
        "'Quillfeather', '', now(), now()) RETURNING id AS own_posting"
    ),
    "profiles": (
        "INSERT INTO profiles (person_id, document) "
        "VALUES (:person, jsonb_build_object('own_rules', CAST(:tag AS text)))"
    ),
    "resumes": (
        "INSERT INTO resumes (person_id, size_bytes, text_state, text) "
        "VALUES (:person, 9, 'found', :tag)"
    ),
    "model_keys": (
        "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at) "
        "VALUES (:person, 'anthropic', convert_to(:tag, 'UTF8'), 'abcd', now())"
    ),
    "filter_words": "INSERT INTO filter_words (person_id, words) VALUES (:person, ARRAY[:tag])",
    "lead_weights": (
        "INSERT INTO lead_weights (person_id, fit, newness, pay, place) "
        "VALUES (:person, 40, 30, 20, 10)"
    ),
    "pasted_links": (
        "INSERT INTO pasted_links (person_id, source, board, external_id) "
        "VALUES (:person, 'greenhouse', 'quillfeather', :tag)"
    ),
    "scores": (
        "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model) "
        "VALUES (:person, :posting, 'scored', 3, :tag, 'a-model')"
    ),
    "unrated_requests": (
        "INSERT INTO unrated_requests (person_id, posting_id, reason, posting_waits) "
        "VALUES (:person, :posting, :tag, true)"
    ),
    "dropped_postings": (
        "INSERT INTO dropped_postings (person_id, posting_id, kind, word) "
        "VALUES (:person, :posting, 'word', :tag)"
    ),
    "model_usage": (
        "INSERT INTO model_usage (person_id, day, purpose, model, calls, input_tokens, "
        "cache_read_tokens, cache_write_tokens, output_tokens) "
        "VALUES (:person, '2026-10-01', 'scoring', :tag, 1, 2, 3, 4, 5)"
    ),
    "lead_stars": "INSERT INTO lead_stars (person_id, posting_id) VALUES (:person, :posting)",
    "lead_marks": (
        "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
        "VALUES (:person, :posting, 'applied', '{}') RETURNING id AS mark"
    ),
    "application_updates": (
        "INSERT INTO application_updates (mark_id, happened_on, stage, note) "
        "VALUES (:mark, '2026-10-01', 'heard-back', :tag)"
    ),
    "lead_questions": (
        "INSERT INTO lead_questions (person_id, about_posting_id, question, answer, finished_at) "
        "VALUES (:person, :posting, :tag, jsonb_build_array(CAST(:tag AS text)), now())"
    ),
    "lead_writings": (
        "INSERT INTO lead_writings (person_id, posting_id, kind, document, finished_at) "
        "VALUES (:person, :posting, 'resume', jsonb_build_object('edited', "
        "CAST(:tag AS text)), now())"
    ),
    "job_notes": (
        "INSERT INTO job_notes (person_id, posting_id, note, agency) "
        "VALUES (:person, :posting, :tag, :tag)"
    ),
    "job_documents": (
        "INSERT INTO job_documents (person_id, posting_id, kind, title, text) "
        "VALUES (:person, :posting, 'resume', :tag, :tag)"
    ),
    "interviews": "INSERT INTO interviews (person_id, thread_id) VALUES (:person, :tag)",
    "checkpoints": (
        "INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint) VALUES (:tag, 'a', '{}')"
    ),
    "checkpoint_blobs": (
        "INSERT INTO checkpoint_blobs (thread_id, channel, version, type) "
        "VALUES (:tag, 'messages', '1', 'msgpack')"
    ),
    "checkpoint_writes": (
        "INSERT INTO checkpoint_writes (thread_id, checkpoint_id, task_id, idx, channel, blob) "
        "VALUES (:tag, 'a', 'b', 0, 'messages', '')"
    ),
}

type Rows = dict[str, set[str]]


def every_row(database_url: str) -> Rows:
    engine = create_engine(database_url)
    with engine.connect() as connection:
        rows = {
            table: set(connection.scalars(text(f"SELECT to_jsonb(row)::text FROM {table} AS row")))
            for table in columns_of(database_url)
        }
    engine.dispose()
    return rows


def plant(database_url: str, person: Someone, posting: int, tag: str) -> Rows:
    """Give the person a row in every table of theirs, and say which rows those are."""
    before = every_row(database_url)
    engine = create_engine(database_url)
    with engine.begin() as connection:
        values: dict[str, Any] = {"user": person.clerk_user_id, "tag": tag}
        for statement in PLANTS.values():
            about = [posting, values["own_posting"]] if ":posting" in statement else [None]
            for one in about:
                made = connection.execute(text(statement), {**values, "posting": one})
                if made.returns_rows:
                    values |= made.one()._asdict()
    engine.dispose()
    after = every_row(database_url)
    return {table: rows - before[table] for table, rows in after.items() if rows - before[table]}
