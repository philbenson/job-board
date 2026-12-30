"""The deletion command: whom it takes, what it refuses, and what it exits with."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from planted_everywhere import PLANTS, every_row, plant
from resume_service import Someone
from sqlalchemy.ext.asyncio import AsyncSession
from table_rows import run

from job_board.database import make_engine, make_sessionmaker
from job_board.deletion import command
from job_board.deletion.command import EXIT_DELETED, EXIT_NOT_DELETED, EXIT_REFUSED, main
from job_board.deletion.removal import StillBeingSaved
from job_board.logging_setup import LOGGER_NAME
from job_board.scoring.who_is_scored import eligible_people
from job_board.settings import sqlalchemy_url


@pytest.fixture
def database_url(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    module_database_url: str,
) -> str:
    """The command's one setting, in a folder with no .env, and a database with no rows in it."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MODEL_KEY_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", module_database_url)
    caplog.set_level("INFO", LOGGER_NAME)
    run(module_database_url, "TRUNCATE people, postings, left_boards RESTART IDENTITY CASCADE")
    return module_database_url


def everyone_scored(database_url: str) -> list[int]:
    async def ask() -> list[int]:
        engine = make_engine(sqlalchemy_url(database_url))
        try:
            async with make_sessionmaker(engine)() as session:
                return await eligible_people(session)
        finally:
            await engine.dispose()

    return asyncio.run(ask())


@pytest.mark.parametrize("named_by", ["number", "sign-in id"])
def test_deletes_that_person_alone_and_scoring_picks_them_no_more(
    database_url: str, caplog: pytest.LogCaptureFixture, named_by: str
) -> None:
    (posting,) = run(
        database_url,
        "INSERT INTO postings (source, board, external_id, title, url, source_updated_at, "
        "first_seen_at, last_seen_at) VALUES ('greenhouse', 'quillfeather', '1001', "
        "'Harbour Engineer', 'https://boards.example.com/1', now(), now(), now()) RETURNING id",
    )
    leaving, staying = Someone(database_url), Someone(database_url)
    planted = {}
    for person, tag in ((leaving, "leaves"), (staying, "stays")):
        planted[person] = plant(database_url, person, posting.id, tag)
        run(
            database_url,
            "UPDATE profiles SET document = CAST(:document AS jsonb) WHERE person_id = :person",
            document=json.dumps({"target_titles": ["Harbour Engineer"]}),
            person=person.person_id(),
        )
    number = leaving.person_id()
    assert everyone_scored(database_url) == [number, staying.person_id()]
    before = every_row(database_url)

    status = main(["--person", str(number) if named_by == "number" else leaving.clerk_user_id])

    assert status == EXIT_DELETED
    assert caplog.messages == [f"person {number}: data deleted"]
    assert everyone_scored(database_url) == [staying.person_id()]
    after = every_row(database_url)
    gone = {table: len(before[table] - after[table]) for table in PLANTS}
    assert gone == {table: len(rows) for table, rows in planted[leaving].items()}
    assert all(after[table] < before[table] for table in PLANTS)
    kept = [row for rows in after.values() for row in rows]
    assert not any("leaves" in row or leaving.clerk_user_id in row for row in kept)
    (left,) = after["left_boards"]
    assert "quillfeather" in left
    assert after["postings"] == before["postings"] - planted[leaving]["postings"]


@pytest.mark.parametrize("nobody", ["7", "9" * 18, "user_2pNobody"])
def test_says_so_and_fails_when_nobody_is_named_so(
    database_url: str, caplog: pytest.LogCaptureFixture, nobody: str
) -> None:
    assert main(["--person", nobody]) == EXIT_NOT_DELETED
    (said,) = caplog.messages
    assert "nobody here has that number or sign-in id" in said
    assert nobody not in said


def test_fails_when_something_of_the_persons_is_still_being_saved(
    database_url: str, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def never_free(session: AsyncSession, person_id: int) -> bool:
        raise StillBeingSaved

    monkeypatch.setattr(command, "delete_everything_of", never_free)
    assert main(["--person", "7"]) == EXIT_NOT_DELETED
    (said,) = caplog.messages
    assert "still being saved" in said


@pytest.mark.parametrize(
    "typed",
    [
        ["--person", "someone@example.com"],
        ["someone@example.com"],
        ["--person", "7", "someone@example.com"],
        ["--someone@example.com"],
        ["--person", "0"],
        ["--person", "-7"],
        ["--person", "\u0667"],  # a seven, but not ASCII's
        ["--person", "9" * 19],  # more than the database's numbers hold
        ["--person", "user_"],
        ["--person", "user_someone@example.com"],
        ["--person"],
        [],
    ],
)
def test_refuses_anything_else_without_repeating_it(
    database_url: str, capfd: pytest.CaptureFixture[str], typed: list[str]
) -> None:
    with pytest.raises(SystemExit) as refusal:
        main(typed)
    assert refusal.value.code == EXIT_REFUSED
    said = "".join(capfd.readouterr())
    assert "by their number here, or by the id" in said
    assert "someone" not in said


def test_refuses_to_start_without_the_databases_address(tmp_path: Path) -> None:
    environment = {name: value for name, value in os.environ.items() if name != "DATABASE_URL"}
    finished = subprocess.run(
        [sys.executable, "-m", "job_board.deletion", "--person", "7"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert finished.returncode == EXIT_REFUSED
    assert "DATABASE_URL" in finished.stderr
    assert "Traceback" not in finished.stderr
