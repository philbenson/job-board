"""The most that a text or a list may hold, checked, and said in the API's description.

The web app says these limits itself, before it sends anything, and its
``frontend/src/api/numberLimits.test.ts`` holds its copies to the description.
``maxLength`` would say something else there: it counts what is sent, and these checks
count what is left once the ends are trimmed and the letters composed, or the repeats
dropped. A list's ``maxItems`` is likewise the most that may be sent. So each number has
a name of its own, which whatever reads the description may pass over.
"""

from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Any

from pydantic import AfterValidator, GetJsonSchemaHandler
from pydantic_core import CoreSchema

from job_board.text.short_text import checked_text, distinct_and_capped

LONGEST_TAKEN = "x-longest-taken"  # characters, as the text is stored
MOST_TAKEN = "x-most-taken"  # items, no two alike


@dataclass(frozen=True, slots=True)
class Published(AfterValidator):
    """A check that keeps to a limit, with that limit beside it in the description."""

    name: str
    limit: int

    def __get_pydantic_json_schema__(
        self, checked: CoreSchema, handler: GetJsonSchemaHandler
    ) -> dict[str, Any]:
        return {**handler(checked), self.name: self.limit}


def text_up_to(noun: str, longest: int) -> Published:
    """The check of one kind of short text, ``checked_text``'s."""
    return Published(checked_text(noun, longest), LONGEST_TAKEN, longest)


def list_up_to[Item](plural: str, most: int, key: Callable[[Item], Hashable]) -> Published:
    """The check of one kind of list, ``distinct_and_capped``'s."""
    return Published(distinct_and_capped(plural, most, key), MOST_TAKEN, most)
