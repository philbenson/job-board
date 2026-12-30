"""The postings and fetch runs tables: their move to several sources, on rows, and their rules."""

import secrets
from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from repository_paths import BACKEND
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError
from table_rows import new_person

ALEMBIC_INI = BACKEND / "alembic.ini"
SEVERAL_SOURCES = "132170732f5e"  # the revision that let in more than Greenhouse
LEVEL_AND_EXPIRY = "cd2e14b3f8d6"  # the revision that added the two columns

# One Greenhouse posting and one failed and one succeeded run, as the fetcher
# wrote them before that revision.
GREENHOUSE_ROWS = """
INSERT INTO postings (source, board, external_id, title, url, source_updated_at, first_seen_at,
                      last_seen_at)
VALUES ('greenhouse', 'ottermere', 4005006007, 'Engineer', 'https://boards.example.com/1',
        '2026-11-01T09:00:00Z', now(), now());
INSERT INTO fetch_runs (source, board, started_at, finished_at, outcome, failure)
VALUES ('greenhouse', 'ottermere', now(), now(), 'succeeded', NULL),
       ('greenhouse', 'ottermere', now(), now(), 'failed', 'timeout');
"""


def add_posting(connection: Connection, **given: object) -> int:
    """One posting, with a key of its own; ``given`` replaces any column's value."""
    values: dict[str, object] = {
        "source": "lever",
        "board": "ottermere",
        "external_id": secrets.token_hex(16),
        "title": "Engineer",
        "url": "https://jobs.example.com/1",
        **given,
    }
    posting_id: int = connection.execute(
        text(
            f"INSERT INTO postings ({', '.join(values)}, first_seen_at, last_seen_at) "
            f"VALUES ({', '.join(f':{name}' for name in values)}, now(), now()) RETURNING id"
        ),
        values,
    ).scalar_one()
    return posting_id


@pytest.fixture
def before_several_sources(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    """One revision before the move, holding Greenhouse rows."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(ALEMBIC_INI)
    revision = ScriptDirectory.from_config(config).get_revision(SEVERAL_SOURCES)
    assert revision is not None
    assert isinstance(revision.down_revision, str)
    command.upgrade(config, revision.down_revision)
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text(GREENHOUSE_ROWS))
    engine.dispose()
    return config


def test_greenhouse_rows_survive_the_move_up_and_back_down(
    database_url: str, before_several_sources: Config
) -> None:
    engine = create_engine(database_url)
    command.upgrade(before_several_sources, SEVERAL_SOURCES)
    with engine.begin() as connection:
        moved = connection.execute(
            text(
                "SELECT external_id, source_updated_at::text, pay_summary, workplace FROM postings"
            )
        ).one()
        assert moved[0] == "4005006007"
        assert moved[1].startswith("2026-11-01")
        assert moved[2:] == (None, None)
        connection.execute(
            text(
                "INSERT INTO fetch_runs (source, board, started_at, finished_at, outcome) "
                "VALUES ('greenhouse', 'ottermere', now(), now(), 'empty')"
            )
        )

    command.downgrade(before_several_sources, "-1")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT external_id FROM postings")).scalar_one() == (
            4005006007
        )
        # The old table knows no empty outcome, and an empty board was a success to it.
        outcomes = connection.execute(text("SELECT outcome FROM fetch_runs ORDER BY id")).scalars()
        assert list(outcomes) == ["succeeded", "failed", "succeeded"]
    engine.dispose()


def test_the_move_back_is_refused_while_another_sources_rows_exist(
    database_url: str, before_several_sources: Config
) -> None:
    engine = create_engine(database_url)
    command.upgrade(before_several_sources, SEVERAL_SOURCES)
    with engine.begin() as connection:
        # An id of digits alone would pass the change of type and leave a row no
        # reader of the old table expects.
        add_posting(connection, source="lever", external_id="77")
    with pytest.raises(RuntimeError, match="postings from sources other than Greenhouse: 1"):
        command.downgrade(before_several_sources, "-1")
    with engine.connect() as connection:
        kept = connection.execute(text("SELECT external_id FROM postings ORDER BY id")).scalars()
        assert list(kept) == ["4005006007", "77"]
    engine.dispose()


def test_a_posting_outlives_the_level_tag_and_expiry_columns_going_and_coming_back(
    database_url: str, before_several_sources: Config
) -> None:
    engine = create_engine(database_url)
    command.upgrade(before_several_sources, LEVEL_AND_EXPIRY)
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE postings SET source_level = 'Senior', expires_at = '2027-01-15'")
        )

    command.downgrade(before_several_sources, "-1")
    command.upgrade(before_several_sources, LEVEL_AND_EXPIRY)

    with engine.connect() as connection:
        kept = connection.execute(
            text("SELECT external_id, source_level, expires_at FROM postings")
        ).one()
        assert tuple(kept) == ("4005006007", None, None)
    engine.dispose()


@pytest.mark.parametrize("workplace", ["remote", "hybrid", "on-site", None])
def test_the_table_takes_each_workplace(migrated_database_url: str, workplace: str | None) -> None:
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:  # rolled back, so nothing is left behind
        add_posting(connection, workplace=workplace)
    engine.dispose()


def test_the_table_refuses_any_other_workplace(migrated_database_url: str) -> None:
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection, pytest.raises(IntegrityError, match="workplace"):
        add_posting(connection, workplace="onsite")
    engine.dispose()


@pytest.mark.parametrize(("source", "owned"), [("own", True), ("own", False), ("lever", True)])
def test_a_posting_has_an_owner_when_its_source_is_own_and_at_no_other_time(
    migrated_database_url: str, source: str, owned: bool
) -> None:
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        owner = new_person(connection) if owned else None
        if source == "own" and owned:
            assert add_posting(connection, source=source, board="", url="", person_id=owner)
        else:
            with pytest.raises(IntegrityError, match="ck_postings_owned_when_own"):
                add_posting(connection, source=source, person_id=owner)
    engine.dispose()


def test_a_posting_keeps_the_sources_level_tag_and_when_it_expires(
    migrated_database_url: str,
) -> None:
    engine = create_engine(migrated_database_url)
    expires = datetime(2027, 1, 15, 9, tzinfo=UTC)
    with engine.connect() as connection:
        told = add_posting(connection, source_level="Senior", expires_at=expires)
        untold = add_posting(connection)
        rows = connection.execute(
            text("SELECT id, source_level, expires_at FROM postings WHERE id IN (:told, :untold)"),
            {"told": told, "untold": untold},
        ).all()
    assert sorted(map(tuple, rows)) == [(told, "Senior", expires), (untold, None, None)]
    engine.dispose()


def job_key(connection: Connection, **given: object) -> str:
    posting = add_posting(connection, **given)
    key: str = connection.execute(
        text("SELECT job_key FROM postings WHERE id = :id"), {"id": posting}
    ).scalar_one()
    return key


OTTERMERE: dict[str, object] = {
    "title": "Data Engineer, Platform",
    "company_name": "Ottermere Analytics",
    "location": "New York, NY",
}


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"title": "DATA ENGINEER, PLATFORM"}, id="case"),
        pytest.param({"title": "  Data  Engineer,\u00a0Platform "}, id="spacing"),
        pytest.param({"title": "Data Engineer \u2013 Platform"}, id="a dash for a comma"),
        pytest.param({"title": "Data Engineer (Platform)"}, id="brackets"),
        pytest.param({"location": "New York NY"}, id="the place's punctuation"),
        pytest.param({"company_name": "Ottermere Analytics, Inc."}, id="Inc"),
        pytest.param({"company_name": "Ottermere Analytics L.L.C."}, id="LLC with stops"),
        pytest.param({"company_name": "Ottermere Analytics Pty Ltd"}, id="two endings"),
        pytest.param({"company_name": None, "board": "ottermere-analytics"}, id="board, hyphen"),
        pytest.param({"company_name": None, "board": "ottermereanalytics"}, id="board, one word"),
        pytest.param({"company_name": None, "board": "ottermere-analytics-inc"}, id="board, inc"),
    ],
)
def test_one_job_written_two_ways_has_one_key(
    migrated_database_url: str, change: dict[str, object]
) -> None:
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        assert job_key(connection, **OTTERMERE) == job_key(connection, **OTTERMERE | change)
    engine.dispose()


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param({"title": "C++ Engineer"}, {"title": "C# Engineer"}, id="C++ and C#"),
        pytest.param({"title": "Engineer"}, {"title": "Engineer II"}, id="a level"),
        pytest.param({"title": "\u6280\u8853\u8005"}, {"title": "\u55b6\u696d"}, id="no Latin"),
        pytest.param({"company_name": "Incline"}, {"company_name": "Line"}, id="Inc within"),
        pytest.param({"company_name": "Larkspur"}, {"company_name": "Quillfeather"}, id="company"),
        pytest.param({"location": "Remote"}, {"location": None}, id="a place and none"),
        pytest.param(
            {"title": "Engineer", "location": "Berlin"},
            {"title": "Engineer Berlin", "location": None},
            id="words moved between fields",
        ),
    ],
)
def test_two_jobs_keep_two_keys(
    migrated_database_url: str, one: dict[str, object], other: dict[str, object]
) -> None:
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        assert job_key(connection, **OTTERMERE | one) != job_key(connection, **OTTERMERE | other)
    engine.dispose()


def test_a_posting_of_any_length_has_a_key(migrated_database_url: str) -> None:
    # Random, so PostgreSQL cannot compress it: an ordinary index on the key
    # refuses an entry past about 2,700 bytes, and the board's fetch with it.
    engine = create_engine(migrated_database_url)
    with engine.connect() as connection:
        assert job_key(connection, title=secrets.token_hex(50_000))
    engine.dispose()


def test_the_settings_cannot_name_the_board_of_a_job_that_a_person_added(
    migrated_database_url: str,
) -> None:
    """Named there, it would count for everybody."""
    engine = create_engine(migrated_database_url)
    refused = pytest.raises(IntegrityError, match="ck_settings_boards_source_is_not_own")
    with engine.connect() as connection, refused:
        connection.execute(text("INSERT INTO settings_boards (source, board) VALUES ('own', '')"))
    engine.dispose()
