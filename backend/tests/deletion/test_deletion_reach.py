"""Deleting a person reaches everything the database holds of theirs.

The tables, columns and foreign keys are read from the migrated database's own catalog, so what a
migration adds is judged with no model naming it. A new table fails until it is either named as
shared, or tied to its person and planted with a row, and a new column of a shared table until it is
named there. Each failure says which is owed.

One shared table also holds rows of one person's, and says whose in a column. Those go with their
owner, and the rows that nobody owns stay.
"""

import secrets
from dataclasses import dataclass

from planted_everywhere import columns_of, every_row, plant
from resume_service import Someone, service_for
from table_rows import run

# What the service keeps that is nobody's, with every column of it. A table or a
# column that says anything of one person, even by an id alone, never belongs here:
# the one exception is in OWNED_ROW_BY_ROW.
SHARED = {
    # Which migrations have run: the service's own, and the interview saver's.
    "alembic_version": {"version_num"},
    "checkpoint_migrations": {"v"},
    "fetch_runs": {
        "id",
        "source",
        "board",
        "started_at",
        "finished_at",
        "outcome",
        "postings_seen",
        "postings_new",
        "postings_closed",
        "failure",
    },
    # Boards named by the links of people who have gone, and the day of it.
    "left_boards": {"source", "board", "left_at"},
    # Boards the fetcher's settings name.
    "settings_boards": {"source", "board"},
    # What a posting's application form asks for.
    "posting_forms": {
        "posting_id",
        "asked_at",
        "read_for",
        "written_answers",
        "long_answers",
    },
    "postings": {
        "id",
        "source",
        "board",
        "external_id",
        "title",
        "company_name",
        "location",
        "url",
        "content_html",
        "first_published_at",
        "source_updated_at",
        "first_seen_at",
        "last_seen_at",
        "closed_at",
        "pay_summary",
        "workplace",
        "source_level",
        "expires_at",
        "job_key",
        "person_id",
    },
}
# The table of SHARED that also holds rows of one person's, and the column that says whose.
# Every query that reads it has to leave other people's rows out, which a table of a
# person's own never asks of anybody. So nothing is added here to save a table.
OWNED_ROW_BY_ROW = {"postings": "person_id"}
A_NEW_TABLE = (
    "A table that holds anything of a person must be deleted with them: give it a foreign key "
    "ON DELETE CASCADE to people, or to a table that has one, in columns that are never null, "
    "and plant a row in PLANTS, in planted_everywhere.py. One that says nothing of any person is "
    "named in SHARED. A materialized view can have no such key, so it may say nothing of any "
    "person."
)
A_NEW_COLUMN = (
    "Every column of a table in SHARED is named there, once it is sure that it says nothing of "
    "any person. One that does belongs in a table that is deleted with them."
)


@dataclass(frozen=True)
class ForeignKey:
    name: str
    table: str
    columns: list[str]
    refers_to: str
    cascades: bool
    always_set: bool  # every column of it is NOT NULL


def foreign_keys_of(database_url: str) -> list[ForeignKey]:
    rows = run(
        database_url,
        "SELECT conname, conrelid::regclass::text, "
        "ARRAY(SELECT attname::text FROM pg_attribute "
        " WHERE attrelid = conrelid AND attnum = ANY(conkey)) AS columns, "
        "confrelid::regclass::text, "
        "confdeltype = 'c' AS cascades, "
        "(SELECT bool_and(attnotnull) FROM pg_attribute "
        " WHERE attrelid = conrelid AND attnum = ANY(conkey)) AS always_set "
        "FROM pg_constraint WHERE contype = 'f'",
    )
    return [ForeignKey(*row) for row in rows]


def gone_with_a_person(keys: list[ForeignKey]) -> set[str]:
    """Every table whose rows all go when their person's row does, ``people`` included."""
    tied = {(key.table, key.refers_to) for key in keys if key.cascades and key.always_set}
    gone = {"people"}
    while more := {table for table, refers_to in tied if refers_to in gone} - gone:
        gone |= more
    return gone


def test_everything_kept_is_shared_or_goes_with_its_person(module_database_url: str) -> None:
    columns = columns_of(module_database_url)
    keys = foreign_keys_of(module_database_url)
    gone = gone_with_a_person(keys)

    assert set(SHARED) <= set(columns), "SHARED names a table that is no longer there"
    assert set(columns) - set(SHARED) - gone == set(), A_NEW_TABLE
    owners = {table: [column] for table, column in OWNED_ROW_BY_ROW.items()}
    assert owners == {
        key.table: key.columns
        for key in keys
        if key.table in SHARED and key.refers_to == "people" and key.cascades
    }, "OWNED_ROW_BY_ROW names each column whose key to people is ON DELETE CASCADE, and no other"
    # Such a key would refuse the deletion, or take rows that are not the person's alone.
    assert [
        key.name
        for key in keys
        if key.table in SHARED and key.refers_to in gone and key.columns != owners.get(key.table)
    ] == [], "A table in SHARED refers to one that is deleted with a person. " + A_NEW_COLUMN
    assert {table: columns[table] for table in SHARED} == SHARED, A_NEW_COLUMN
    # Any other kind of key would refuse the deletion, or leave a row.
    assert [
        key.name for key in keys if key.table in gone and key.refers_to in gone and not key.cascades
    ] == [], "Every foreign key from one table of a person's to another must be ON DELETE CASCADE"


async def test_nothing_of_the_person_is_left_and_everyone_elses_is(
    module_database_url: str,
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
    tables = set(columns_of(module_database_url))
    owned = tables - set(SHARED) | set(OWNED_ROW_BY_ROW)
    assert set(theirs) == set(others) == owned, "PLANTS misses a table. " + A_NEW_TABLE
    before = every_row(module_database_url)

    async with service_for(module_database_url) as service:
        deleted = await service.client.delete("/me", headers=leaving.headers)

    assert deleted.status_code == 204
    after = every_row(module_database_url)
    assert {table: after[table] for table in tables - set(SHARED)} == {
        table: rows for table, rows in others.items() if table not in SHARED
    }
    assert {table: after[table] for table in set(SHARED) - {"left_boards"}} == {
        table: before[table] - theirs.get(table, set()) for table in set(SHARED) - {"left_boards"}
    }
    # The one table a deletion writes to says which board, and nothing of who linked it.
    (left,) = after["left_boards"]
    assert "quillfeather" in left
    assert tag not in left and leaving.clerk_user_id not in left
