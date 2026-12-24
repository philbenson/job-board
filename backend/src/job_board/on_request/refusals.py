"""What a person is told when they may not ask for one more: the refusals every kind shares.

A refusal says which of the reasons it is and quotes nothing that was asked.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Any

from fastapi import HTTPException, status

from job_board.marks.routes import NO_SUCH_LEAD
from job_board.on_request.taking import NoneLeft, NoSuchLead, NoWorkingKey, StillRunning
from job_board.people import Refused

NOT_A_LEAD: dict[int | str, dict[str, Any]] = {
    404: {"model": Refused, "description": "No such lead"}
}


@dataclass(frozen=True)
class Refusals:
    """One kind's own sentences."""

    no_working_key: str
    still_running: str
    none_left: str  # up to "in", after which the wait is named


def in_words(wait: timedelta) -> str:
    """How long from now, in hours and minutes, as no time zone of theirs is known."""
    hours, minutes = divmod(max(1, ceil(wait / timedelta(minutes=1))), 60)
    return " and ".join(
        f"{count} {unit}" if count == 1 else f"{count} {unit}s"
        for count, unit in ((hours, "hour"), (minutes, "minute"))
        if count
    )


@contextmanager
def refused_as(said: Refusals) -> Iterator[None]:
    """Answers whoever may not ask for one more with the kind's own sentence."""
    try:
        yield
    except NoWorkingKey:
        raise HTTPException(status.HTTP_409_CONFLICT, said.no_working_key) from None
    except NoSuchLead:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_LEAD) from None
    except StillRunning:
        raise HTTPException(status.HTTP_409_CONFLICT, said.still_running) from None
    except NoneLeft as none:
        wait = in_words(none.next_at - datetime.now(UTC))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, f"{said.none_left} {wait}."
        ) from None
