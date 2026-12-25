"""The line a printed report opens on: what was measured, so two saved reports can be told apart.

The digest changes with any change to the instructions, committed or not. It
covers nothing else the model is sent, so a change to the description of a
tool or of a field of the answer leaves the line as it was.
"""

from datetime import date
from hashlib import sha256

from job_board.providers.provider import Effort

_DIGITS = 8  # enough to tell apart the versions of one text


def run_line(model: str, effort: Effort, instructions: str, day: date) -> str:
    digest = sha256(instructions.encode()).hexdigest()[:_DIGITS]
    return f"Measured: {model}, effort {effort}, instructions {digest}, on {day.isoformat()}"
