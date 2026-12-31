"""A document that a person keeps beside a job, and the rules of each part of it.

It is their own text, brought by them. What the app writes about a job, a brief or a tailored
resume, is ``job_board.writings``'s and is never one of these.
"""

from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from job_board.postings.posting_text import MAX_FIELD_CHARACTERS
from job_board.table_codes import DocumentKind
from job_board.text.days import day_up_to_today
from job_board.text.length_limits import LONGEST_TAKEN, Published, text_up_to
from job_board.text.long_text import checked_writing
from job_board.text.short_text import none_if_blank

MAX_TITLE_LENGTH = MAX_FIELD_CHARACTERS
MAX_ABOUT_LENGTH = 1_000
# Some twenty pages. A longer one, with its letters of four bytes each, does not fit in the
# largest body that a request may have (``job_board.web.body_limit``).
MAX_DOCUMENT_LENGTH = 60_000


class DocumentToWrite(BaseModel):
    """The body that adds a document, or takes the place of all that one says.

    Every field is there, null or not, as in a note: a writer that does not know one is refused,
    where it would otherwise empty what it never showed.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    kind: DocumentKind
    title: Annotated[str, text_up_to("a title", MAX_TITLE_LENGTH)]
    about: (
        Annotated[
            str,
            Published(
                none_if_blank(checked_writing("a description", MAX_ABOUT_LENGTH)),
                LONGEST_TAKEN,
                MAX_ABOUT_LENGTH,
            ),
        ]
        | None
    ) = Field(description="What it is and how it stands, such as a draft that was not sent.")
    # Not strict, since a day is a text in JSON.
    written_on: Annotated[date, Field(strict=False), AfterValidator(day_up_to_today())] | None
    text: Annotated[
        str,
        Published(
            checked_writing("a document", MAX_DOCUMENT_LENGTH), LONGEST_TAKEN, MAX_DOCUMENT_LENGTH
        ),
    ]


class Document(BaseModel):
    """A document as it is kept. The text is what the person brought, and no HTML is meant by it.

    What is stored is not held to the rules again. A job can hold more than a million letters of
    these, and each check goes over every one.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: DocumentKind
    title: str
    about: str | None
    written_on: date | None = Field(description="A day, with no time and no time zone.")
    text: str
