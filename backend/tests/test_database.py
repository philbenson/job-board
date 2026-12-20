from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

import job_board
from job_board.database import make_engine

SOURCE = Path(job_board.__file__).parent


async def test_a_failed_statements_text_holds_none_of_its_values(module_database_url: str) -> None:
    engine = make_engine(module_database_url)
    try:
        async with engine.connect() as connection:
            with pytest.raises(DBAPIError) as failure:
                await connection.execute(text("SELECT 1 / 0, :place"), {"place": "Zanzibar"})
    finally:
        await engine.dispose()

    assert "SELECT 1 / 0" in str(failure.value)
    assert "Zanzibar" not in str(failure.value)


def test_no_other_engine_is_made_where_people_are_real() -> None:
    makers = {
        str(module.relative_to(SOURCE))
        for module in SOURCE.rglob("*.py")
        if "create_async_engine(" in module.read_text()
    }

    # The evaluation's people are made up, in a database of its own.
    assert makers == {"database.py", "evaluation/interview.py"}
