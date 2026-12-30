"""What the service keeps of a text, held to the web app's copy of the same rules.

That copy is ``frontend/src/components/controls/storedText.ts``, by which the web app counts a text
and finds one it sent among what is kept. The ``storedText.test.ts`` beside it reads the same file
as this one, so once a rule and the file change, the other side's test fails until it follows.
"""

import json
from typing import Any

import pytest
from pydantic_core import PydanticCustomError
from repository_paths import TESTS

from job_board.interview.answer_text import checked_answer
from job_board.resumes.text_rules import checked_resume_text

STORED = TESTS / "stored_texts.json"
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
