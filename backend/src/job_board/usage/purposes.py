"""What a person's key is used for, as one list the table, the counting and the answers share."""

from typing import Literal, get_args

# A new purpose needs a migration too, for the table's check constraint.
Purpose = Literal["scoring", "interview", "questions", "briefs", "resumes"]
PURPOSES: tuple[Purpose, ...] = get_args(Purpose)


def purpose_is_known(column: str) -> str:
    """The check constraint's condition: the column holds one of the purposes."""
    purposes = ", ".join(f"'{purpose}'" for purpose in PURPOSES)
    return f"{column} IN ({purposes})"
