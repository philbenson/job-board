"""The models and the migrations at head build the same schema.

``tests/schema_catalog.py`` says what of a schema is compared. Only the public one is
read, so a model placed in another schema fails the test: its table goes unread.
"""

from per_run_database import per_run_database, server_url
from schema_catalog import catalog, differences
from sqlalchemy import create_engine

from job_board.models import Base


# Needed beside alembic check, which never compares a partial index's WHERE or a check constraint's
# expression, and skips server defaults, identity kinds and generated columns' expressions because
# migrations/env.py leaves compare_server_default off.
def test_the_models_and_the_migrations_build_the_same_catalog(migrated_database_url: str) -> None:
    with per_run_database(server_url()) as models_database_url:
        engine = create_engine(models_database_url)
        Base.metadata.create_all(engine)
        engine.dispose()
        from_models = catalog(models_database_url)
    from_migrations = catalog(migrated_database_url)

    # A table the read misses would be compared on neither side and pass unseen.
    read = {table for table, kind, _ in from_models if kind == "column"}
    assert read == set(Base.metadata.tables)
    found = differences(models=from_models, migrations=from_migrations)
    assert not found, "\n".join(found)
