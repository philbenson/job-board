"""A posting's number in a route's path. A number that no posting could have is refused with 422."""

from typing import Annotated

from fastapi import Path

from job_board.models import LARGEST_BIGINT

PostingId = Annotated[int, Path(ge=1, le=LARGEST_BIGINT)]
