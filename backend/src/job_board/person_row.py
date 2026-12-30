"""A person's own row: the turn that a change of theirs takes at it, and whether it is still there.

Everything kept of a person hangs on this row by a foreign key. One whose data was deleted has no
row, and the database refuses whatever is written for them.
"""

from psycopg.errors import ForeignKeyViolation
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from job_board.models import Base, Person


async def take_turn(session: AsyncSession, person_id: int) -> None:
    """Hold the person's own row until the transaction ends, so that whatever else takes it waits.
    What only refers to the row by a foreign key does not.

    A caller takes it before any other row of theirs, as a deletion does, or the two could each
    wait for a row that the other holds.
    """
    await session.execute(
        select(Person.id).where(Person.id == person_id).with_for_update(key_share=True)
    )


async def person_is_gone(session: AsyncSession, person_id: int) -> bool:
    return not await session.scalar(select(exists().where(Person.id == person_id)))


def says_person_is_gone(error: IntegrityError) -> bool:
    """Read from what the constraint refers to, so a new table of a person's data
    is covered with nothing added here.
    """
    if not isinstance(error.orig, ForeignKeyViolation):
        return False
    refusal = error.orig.diag
    table = Base.metadata.tables.get(refusal.table_name or "")
    return table is not None and any(
        key.name == refusal.constraint_name and key.referred_table is Person.__table__
        for key in table.foreign_key_constraints
    )
