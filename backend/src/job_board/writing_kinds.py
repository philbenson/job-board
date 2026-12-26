"""What a model can write about one lead, as one list the table and the code share."""

from typing import Literal, get_args

# A new kind needs a migration too, for the table's check constraint.
WritingKind = Literal["brief", "resume"]
WRITING_KINDS: tuple[WritingKind, ...] = get_args(WritingKind)
