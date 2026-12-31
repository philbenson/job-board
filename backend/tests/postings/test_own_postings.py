"""What a person's own jobs rest on elsewhere: the database's keys, and a list of the page."""

import re

from repository_paths import REPOSITORY
from table_rows import run

from job_board.postings.own import HOLD_A_JOB_BACK, WHAT_A_RATING_READS


def test_a_removal_deletes_every_row_that_would_hold_a_job_back(module_database_url: str) -> None:
    """A new table that refers to the postings goes with one, lets go of it, or is deleted first."""
    keys = run(
        module_database_url,
        "SELECT conrelid::regclass::text AS from_table, confrelid::regclass::text AS to_table, "
        "confdeltype AS then FROM pg_constraint WHERE contype = 'f'",
    )
    first = {table.__tablename__ for table in HOLD_A_JOB_BACK}
    gone = {"postings", *first}
    while (
        more := {key.from_table for key in keys if key.then == "c" and key.to_table in gone} - gone
    ):
        gone |= more
    # "c" cascades and "n" sets null: any other key refuses that the row it refers to goes.
    refuses = {(key.from_table, key.to_table) for key in keys if key.then not in ("c", "n")}
    assert {held for held in refuses if held[1] in gone} == {(table, "postings") for table in first}


def test_the_page_names_the_fields_that_a_rating_reads() -> None:
    """When one of these is changed, the page says that a rated job is not rated again."""
    fields = REPOSITORY / "frontend" / "src" / "components" / "ownJobs" / "ownJobFields.ts"
    listed = re.search(r"READ_BY_A_RATING\b[^=]*= new Set\(\[(.*?)\]\)", fields.read_text(), re.S)
    assert listed is not None
    kept_as = {"company": "company_name", "description": "content_html"}
    named = re.findall(r"'(\w+)'", listed[1])
    assert {kept_as.get(name, name) for name in named} == WHAT_A_RATING_READS
