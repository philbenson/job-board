"""What the service keeps of a text, held to the web app's copy of the same rules.

The web app counts a text, and finds one it sent among what is kept, by its own copy
in ``frontend/src/components/controls/storedText.ts``. Its ``storedText.test.ts`` beside
it reads the file that is read here, so once a rule changes and the file with it, the
other side's test fails until it follows.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic_core import PydanticCustomError

from job_board.interview.answer_text import checked_answer
from job_board.resumes.text_rules import checked_resume_text

STORED = Path(__file__).with_name("stored_texts.json")
TEXTS: list[dict[str, Any]] = json.loads(STORED.read_text(encoding="utf-8"))


@pytest.mark.parametrize("text", TEXTS, ids=lambda text: text["with"])
def test_keeps_of_each_text_what_the_web_app_counts(text: dict[str, Any]) -> None:
    for check, kept in (
        (checked_answer, text["kept"]),
        (checked_resume_text, text["kept_of_a_resume"]),
    ):
        if kept == "":  # what the web app makes of a text that shows nothing
            with pytest.raises(PydanticCustomError, match="cannot be blank"):
                check(text["sent"])
        else:
            assert check(text["sent"]) == kept
