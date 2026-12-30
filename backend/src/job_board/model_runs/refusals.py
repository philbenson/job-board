"""What a person is told when they may not ask for one more: the refusals every kind shares.

A refusal says which of the reasons it is and quotes nothing that was asked.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status

from job_board.model_runs.asking import (
    NoneLeft,
    NoSuchLead,
    NoTextYet,
    NoWorkingKey,
    StillRunning,
)
from job_board.web.recognized_refusals import NO_SUCH_LEAD, LeadNotThere
from job_board.web.wait_in_words import in_words

NOT_A_LEAD: dict[int | str, dict[str, Any]] = {
    404: {"model": LeadNotThere, "description": "No such lead"}
}
NO_TEXT_YET = "Add the posting's text first."


@dataclass(frozen=True)
class Refusals:
    no_working_key: str
    still_running: str
    none_left: str  # up to "in", after which the wait is named


@contextmanager
def refused_as(said: Refusals) -> Iterator[None]:
    try:
        yield
    except NoWorkingKey:
        raise HTTPException(status.HTTP_409_CONFLICT, said.no_working_key) from None
    except NoSuchLead:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_SUCH_LEAD) from None
    except NoTextYet:
        raise HTTPException(status.HTTP_409_CONFLICT, NO_TEXT_YET) from None
    except StillRunning:
        raise HTTPException(status.HTTP_409_CONFLICT, said.still_running) from None
    except NoneLeft as none:
        wait = in_words(none.next_at - datetime.now(UTC))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, f"{said.none_left} {wait}."
        ) from None
