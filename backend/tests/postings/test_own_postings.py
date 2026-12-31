"""What a removal of a person's own job has to delete, against what the database holds."""

from table_rows import run

from job_board.postings.own import HOLD_A_JOB_BACK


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
