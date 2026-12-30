"""The headings a tailored resume may have: the person's own, and a few that claim nothing."""

from collections.abc import Sequence

from job_board.model_runs.replies import line_in
from job_board.text.plain_words import on_one_line, plain

LONGEST_HEADING = 100  # a job, its company and its dates fit on such a line
INSTEAD = "Other"  # in the place of a heading that is neither
# Each says what kind of thing stands under it, and nothing of the person.
PLAIN_HEADINGS = (
    "Summary",
    "Experience",
    "Work experience",
    "Relevant experience",
    "Earlier experience",
    "Projects",
    "Skills",
    "Education",
    "Languages",
    "Publications",
    "Volunteering",
    INSTEAD,
)


def _read(heading: str) -> str:
    return on_one_line(plain(heading)).strip(" :")


def heading_in(sent: object, own: Sequence[str]) -> str | None:
    """The heading sent, as the person's text or the list writes it. None when neither has it."""
    text = line_in(sent, longest=LONGEST_HEADING)
    if text is None:
        return None
    own_headings = (line for line in own if len(line) <= LONGEST_HEADING)
    wanted = _read(text)
    return next((one for one in (*own_headings, *PLAIN_HEADINGS) if _read(one) == wanted), None)
