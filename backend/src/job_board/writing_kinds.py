"""What a model can write about one lead, as one list the table and the code share."""

from typing import Literal, get_args

# A new kind needs a migration too, for the table's check constraint.
WritingKind = Literal["brief", "resume"]
WRITING_KINDS: tuple[WritingKind, ...] = get_args(WritingKind)


def writing_kind_is_known(column: str) -> str:
    """The check constraint's condition: the column holds one of the kinds."""
    kinds = ", ".join(f"'{kind}'" for kind in WRITING_KINDS)
    return f"{column} IN ({kinds})"
