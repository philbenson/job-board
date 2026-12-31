"""The one rule of a web address that a person gives in a field for one."""

from typing import Annotated

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError, Url, ValidationError

from job_board.text.length_limits import text_up_to

MAX_ADDRESS_LENGTH = 2_048  # as much as any browser takes, and more than a job's own address holds


def _of_the_web(address: str) -> str:
    """Refuses, without repeating it, what a page would not make a link of.

    ``Url`` reads an address by the standard that a browser does, so this is the rule of
    ``isWebAddress`` in ``frontend/src/components/job/webAddress.ts``.
    """
    try:
        scheme = Url(address).scheme
    except ValidationError:
        scheme = None
    if scheme not in ("https", "http"):
        raise PydanticCustomError(
            "address_not_of_the_web",
            "An address must be a web address, which starts with https:// or http://",
        )
    return address


WebAddress = Annotated[
    str, text_up_to("an address", MAX_ADDRESS_LENGTH), AfterValidator(_of_the_web)
]
