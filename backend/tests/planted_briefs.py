"""A person with all that a brief needs, their earlier briefs, and a model that writes them."""

import json
import uuid
from typing import Any

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from planted_leads import Planted, Reader
from planted_questions import save_key
from profile_requests import run
from pydantic import Field
from scripted_model import Hold, ScriptedModel

from job_board.writing_kinds import WritingKind

RESUME = "Mara Quill\nWrote Go at Quillfeather for six years.\nLed a team of eight."
PROFILE: dict[str, Any] = {
    "target_titles": ["Harbour Engineer"],
    "skills": {"skills": [{"name": "Crane rigging", "years": 3}]},
    "gaps": {"apply_with": ["Kubernetes"], "trade_offs": []},
}
DRAFT: dict[str, Any] = {
    "job": ["You would build the platform."],
    "fits": [
        {"asked": "Go", "have": "Six years of it.", "words": "Wrote Go at Quillfeather"},
        {"asked": "Cranes", "have": "Three years of rigging.", "words": "Crane rigging, 3 years"},
    ],
    "gaps": [{"asked": "Kubernetes", "say": "Say it is new to you."}],
    "questions": ["Who runs the platform?"],
    "not_said": ["The pay."],
}


class BriefModel(ScriptedModel):
    """The scripted model, asked for a form: it gives the reply as it came, as a provider does."""

    forms: list[object] = Field(default_factory=list)

    def with_structured_output(
        self, schema: Any, *, include_raw: bool = False, **kwargs: Any
    ) -> Runnable[LanguageModelInput, Any]:
        assert include_raw
        self.forms.append(schema)
        return self | RunnableLambda(
            lambda reply: {"raw": reply, "parsed": None, "parsing_error": None}
        )


def writing(*replies: AIMessage | BaseException | Hold) -> BriefModel:
    return BriefModel(messages=iter(()), script=list(replies))


def drafted(**fields: Any) -> AIMessage:
    """A reply that is a whole brief, with these fields in the place of its own."""
    return AIMessage(json.dumps({**DRAFT, **fields}))


def save_resume(
    planted: Planted, reader: Reader, *, text: str = RESUME, checked: bool = True
) -> None:
    run(
        planted.database_url,
        "INSERT INTO resumes (person_id, object_key, size_bytes, text_state, text, text_checked_at)"
        " VALUES (:person, :key, 9, 'found', :text, "
        "CASE WHEN CAST(:checked AS boolean) THEN now() END)",
        person=reader.id,
        key=f"resumes/{uuid.uuid4()}.pdf",
        text=text,
        checked=checked,
    )


def person_ready(planted: Planted, *, provider: str = "anthropic") -> Reader:
    """A person with a working key, a checked resume and a profile."""
    reader = planted.person(PROFILE)
    save_key(planted, reader, provider=provider)
    save_resume(planted, reader)
    return reader


def lead(planted: Planted, reader: Reader, *, says: str | None = None, **values: Any) -> int:
    """A posting rated for the person, whose own text is ``says``."""
    posting = planted.posting(**values)
    if says is not None:
        planted.change(posting, content_html=says)
    planted.score(reader, posting)
    return posting


def asked_for(
    planted: Planted,
    reader: Reader,
    posting: int,
    *,
    seconds_ago: float,
    failure: str | None = None,
    finished: bool = True,
    kind: WritingKind = "brief",
) -> int:
    """An earlier one's row, a brief's or another kind's: written, unless failed or unfinished."""
    document = {
        **DRAFT,
        "fits": [],
        "job": ["An earlier brief."],
        "dropped": 0,
        "posting_digest": "of another text",
    }
    (row,) = run(
        planted.database_url,
        "INSERT INTO lead_writings (person_id, posting_id, kind, asked_at, finished_at, failure, "
        "document) VALUES (:person, :posting, :kind, now() - make_interval(secs => :ago), "
        "CASE WHEN :finished THEN now() END, CAST(:failure AS text), "
        "CASE WHEN :written THEN CAST(:document AS jsonb) END) RETURNING id",
        person=reader.id,
        posting=posting,
        kind=kind,
        ago=seconds_ago,
        finished=finished,
        failure=failure,
        written=finished and failure is None,
        document=json.dumps(document),
    )
    brief_id: int = row.id
    return brief_id


def brief_rows(planted: Planted, reader: Reader) -> list[tuple[Any, ...]]:
    """Of each brief kept for a person, oldest first: its id, posting, first line and end."""
    rows = run(
        planted.database_url,
        "SELECT id, posting_id, document->'job'->>0, finished_at IS NOT NULL, failure "
        "FROM lead_writings WHERE person_id = :person ORDER BY id",
        person=reader.id,
    )
    return [tuple(row) for row in rows]
