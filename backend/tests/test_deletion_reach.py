"""Deleting a person reaches every table that holds something of theirs.

The tables and their foreign keys are read from the migrated database's own
catalog, so a table that a migration adds is judged here with no model or list
naming it. A new table fails until it is either named as shared, or tied to its
person and planted with a row, and the failure says which is owed.
"""

import secrets
from dataclasses import dataclass
from typing import Any

from local_s3 import LocalBucket
from resume_service import Someone, run, service_for, storage_settings
from sqlalchemy import create_engine, text

# What the service keeps that is nobody's, each with why. A table that says
# anything of one person, even by an id alone, never belongs here.
SHARED = {
    "alembic_version": "which migrations have run",
    "checkpoint_migrations": "which of the interview saver's migrations have run",
    "fetch_runs": "each reading of a job board",
    "left_boards": "boards that links named whose person has gone, without the person",
    "posting_forms": "what a posting's application form asks for",
    "postings": "the jobs themselves",
}
A_NEW_TABLE = (
    "A table that holds anything of a person must be deleted with them: give it a foreign key "
    "ON DELETE CASCADE to people, or to a table that has one, in columns that are never null, "
    "and plant a row in PLANTS. One that says nothing of any person is named in SHARED."
)


@dataclass(frozen=True)
class ForeignKey:
    name: str
    table: str
    refers_to: str
    cascades: bool
    always_set: bool  # every column of it is declared never null


def tables_of(database_url: str) -> set[str]:
    rows = run(
        database_url,
        "SELECT relname FROM pg_class WHERE relkind IN ('r', 'p') "
        "AND relnamespace = 'public'::regnamespace",
    )
    return {row.relname for row in rows}


def foreign_keys_of(database_url: str) -> list[ForeignKey]:
    rows = run(
        database_url,
        "SELECT conname, own.relname AS own, referred.relname AS referred, "
        "confdeltype = 'c' AS cascades, "
        "(SELECT bool_and(attnotnull) FROM pg_attribute "
        " WHERE attrelid = conrelid AND attnum = ANY(conkey)) AS always_set "
        "FROM pg_constraint "
        "JOIN pg_class AS own ON own.oid = conrelid "
        "JOIN pg_class AS referred ON referred.oid = confrelid "
        "WHERE contype = 'f' AND own.relnamespace = 'public'::regnamespace",
    )
    return [ForeignKey(*row) for row in rows]


def gone_with_a_person(keys: list[ForeignKey]) -> set[str]:
    """Every table whose rows all go when their person's row does, that row's own included."""
    tied = {(key.table, key.refers_to) for key in keys if key.cascades and key.always_set}
    gone = {"people"}
    while more := {table for table, refers_to in tied if refers_to in gone} - gone:
        gone |= more
    return gone


def test_every_table_is_shared_or_goes_with_its_person(module_database_url: str) -> None:
    tables = tables_of(module_database_url)
    keys = foreign_keys_of(module_database_url)
    gone = gone_with_a_person(keys)

    assert set(SHARED) <= tables, "SHARED names a table that is no longer there"
    assert tables - set(SHARED) - gone == set(), A_NEW_TABLE
    # A shared table tied to a person would lose rows that are not theirs alone.
    assert gone & set(SHARED) == set(), "A table in SHARED is deleted with a person: " + A_NEW_TABLE
    # Any other kind of key between a person's tables would refuse the deletion, or leave a row.
    assert [
        key.name for key in keys if key.table in gone and key.refers_to in gone and not key.cascades
    ] == [], "Every foreign key from one table of a person's to another must be ON DELETE CASCADE"


# One row for each table of a person's, in an order that lets each use what the
# ones above it gave back. :tag is the person's own and stands in what they wrote.
PLANTS = {
    "people": "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id AS person",
    "profiles": (
        "INSERT INTO profiles (person_id, document) "
        "VALUES (:person, jsonb_build_object('own_rules', CAST(:tag AS text)))"
    ),
    "resumes": (
        "INSERT INTO resumes (person_id, object_key, size_bytes, text_state, text) "
        "VALUES (:person, 'resumes/' || :person || '.pdf', 9, 'found', :tag)"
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
    "dropped_postings": (
        "INSERT INTO dropped_postings (person_id, posting_id, kind, word) "
        "VALUES (:person, :posting, 'word', :tag)"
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
    """Each table's rows, whole, as text."""
    engine = create_engine(database_url)
    with engine.connect() as connection:
        rows = {
            table: set(
                connection.scalars(text(f'SELECT to_jsonb(row)::text FROM "{table}" AS row'))
            )
            for table in tables_of(database_url)
        }
    engine.dispose()
    return rows


def plant(database_url: str, person: Someone, posting: int, tag: str) -> Rows:
    """Give the person a row in every table of theirs, and say which rows those are."""
    before = every_row(database_url)
    engine = create_engine(database_url)
    with engine.begin() as connection:
        values: dict[str, Any] = {"user": person.clerk_user_id, "tag": tag, "posting": posting}
        for statement in PLANTS.values():
            made = connection.execute(text(statement), values)
            if made.returns_rows:
                values |= made.one()._asdict()
    engine.dispose()
    after = every_row(database_url)
    return {table: rows - before[table] for table, rows in after.items() if rows - before[table]}


async def test_nothing_of_the_person_is_left_and_everyone_elses_is(
    module_database_url: str, local_s3: str, s3_bucket: LocalBucket
) -> None:
    (posting,) = run(
        module_database_url,
        "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
        "first_seen_at, last_seen_at) VALUES ('greenhouse', 'quillfeather', '1001', "
        "'Harbour Engineer', 'https://boards.example.com/1', now(), now(), now()) RETURNING id",
    )
    leaving, staying = Someone(module_database_url), Someone(module_database_url)
    tag = secrets.token_hex(12)
    theirs = plant(module_database_url, leaving, posting.id, tag)
    others = plant(module_database_url, staying, posting.id, secrets.token_hex(12))
    owned = tables_of(module_database_url) - set(SHARED)
    assert set(theirs) == set(others) == owned, "PLANTS misses a table. " + A_NEW_TABLE
    s3_bucket.put(leaving.key(), b"%PDF-1")
    s3_bucket.put(staying.key(), b"%PDF-2")
    before = every_row(module_database_url)

    async with service_for(
        module_database_url, **storage_settings(local_s3, s3_bucket.name)
    ) as service:
        deleted = await service.client.delete("/me", headers=leaving.headers)

    assert deleted.status_code == 204
    after = every_row(module_database_url)
    assert {table: after[table] for table in owned} == others
    assert s3_bucket.stored_keys() == [staying.key()]
    shared = set(SHARED) - {"left_boards"}
    assert {table: after[table] for table in shared} == {table: before[table] for table in shared}
    # The one table a deletion writes to says which board, and nothing of who linked it.
    (left,) = after["left_boards"]
    assert "quillfeather" in left
    assert tag not in left and leaving.clerk_user_id not in left
