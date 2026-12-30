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

    A change of a mark or its updates takes it, and so do a link they paste, anything they ask a
    model to write, the keeping or the throwing away of a brief or a tailored resume, and the
    deletion of their data. So does the reading of what they did about a job
    (``job_board/standing.py``), which waits for a change under way. A star does not.
    """
    await session.execute(
        select(Person.id).where(Person.id == person_id).with_for_update(key_share=True)
    )


async def person_is_gone(session: AsyncSession, person_id: int) -> bool:
    """Whether the person's row is no longer there: everything kept of them was deleted."""
    return not await session.scalar(select(exists().where(Person.id == person_id)))


def says_person_is_gone(error: IntegrityError) -> bool:
    """Whether the write was refused because its person is no longer there.

    Read from what the constraint refers to, so a new table of a person's data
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
