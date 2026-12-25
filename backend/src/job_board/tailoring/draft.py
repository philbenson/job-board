"""The form a tailored resume is asked for in.

The schema a provider is sent holds no bounds, since each takes only a part of JSON
schema (their pages, read on 2026-12-25). What is kept of a reply is settled in
``job_board.tailoring.tailored``.
"""

from pydantic import BaseModel, Field

MOST_SOURCES = 3  # a line that rests on more is a paragraph, which nobody checks against them


class DraftLine(BaseModel):
    """One line of the tailored resume."""

    text: str = Field(description="The line, in plain text.")
    rests_on: list[int] = Field(
        description="The numbers of the lines of the resume that say all it says: "
        f"one to {MOST_SOURCES}."
    )


class DraftSection(BaseModel):
    """Lines under one heading."""

    heading: str = Field(description="A heading of the resume itself, or one of the plain ones.")
    lines: list[DraftLine] = Field(description="The lines under it, the most important first.")


class Draft(BaseModel):
    """A resume cut and ordered for one job."""

    contact: list[int] = Field(
        description="The numbers of the resume's lines with the person's name, address, "
        "telephone number, email address and links."
    )
    sections: list[DraftSection] = Field(
        description="Everything else, the most important for the job first."
    )
