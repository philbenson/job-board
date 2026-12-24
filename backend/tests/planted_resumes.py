"""What a model writes of a person's resume for a job, and what was written of it before.

The person, their resume and their leads are ``planted_briefs``'s.
"""

import json
from typing import Any

from langchain_core.messages import AIMessage
from planted_briefs import RESUME
from planted_leads import Planted, Reader
from profile_requests import run

OWN = RESUME.splitlines()
DRAFT: dict[str, Any] = {
    "contact": [1],
    "sections": [
        {
            "heading": "Experience",
            "lines": [
                {"text": "Led a team of eight.", "rests_on": [3]},
                {"text": "Six years of Go at Quillfeather.", "rests_on": [2]},
            ],
        }
    ],
}
AS_TEXT = "Mara Quill\n\nExperience\nLed a team of eight.\nSix years of Go at Quillfeather."


def one_line(text: str, *rests_on: int) -> list[dict[str, Any]]:
    """The sections of a resume that is this line."""
    lines = [{"text": text, "rests_on": list(rests_on)}]
    return [{"heading": "Experience", "lines": lines}]


def drafted_resume(**fields: Any) -> AIMessage:
    """A reply that is a whole one, with these fields in the place of its own."""
    return AIMessage(json.dumps({**DRAFT, **fields}))


def kept_resumes(planted: Planted, reader: Reader) -> list[tuple[Any, ...]]:
    """Of each kept for a person, oldest first: its id, first line, own text, end and failure."""
    rows = run(
        planted.database_url,
        "SELECT id, document->'sections'->0->'lines'->0->>'text', document->>'edited', "
        "finished_at IS NOT NULL, failure FROM lead_writings "
        "WHERE person_id = :person AND kind = 'resume' ORDER BY id",
        person=reader.id,
    )
    return [tuple(row) for row in rows]
