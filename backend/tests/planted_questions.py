"""A person's key and the questions they asked before, planted for a test of what
asks a model for them.
"""

import base64
import json
import secrets
from typing import Any

from planted_leads import Planted, Reader
from profile_requests import run
from settings_for_tests import MODEL_KEY_ENCRYPTION_KEY

from job_board.model_key.sealing import seal

SERVICE_KEY = base64.urlsafe_b64decode(MODEL_KEY_ENCRYPTION_KEY)
KEY = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
# Each way a person's saved key stops being the one a run holds, as what the service writes.
KEY_GOES = {
    "removed": "DELETE FROM model_keys WHERE person_id = :person",
    "replaced": "UPDATE model_keys SET sealed_key = '\\x00' WHERE person_id = :person",
    "refused": "UPDATE model_keys SET failure = 'rejected', failed_at = now() "
    "WHERE person_id = :person",
}


def save_key(
    planted: Planted, reader: Reader, *, provider: str = "anthropic", failure: str | None = None
) -> None:
    run(
        planted.database_url,
        "INSERT INTO model_keys (person_id, provider, sealed_key, last_four, checked_at, failure, "
        "failed_at) VALUES (:person, :provider, :sealed, :last_four, now(), "
        "CAST(:failure AS text), CASE WHEN CAST(:failure AS text) IS NOT NULL THEN now() END)",
        person=reader.id,
        provider=provider,
        sealed=seal(KEY, reader.id, provider, service_key=SERVICE_KEY),
        last_four=KEY[-4:],
        failure=failure,
    )


def asked_before(
    planted: Planted,
    reader: Reader,
    *,
    seconds_ago: float,
    failure: str | None = None,
    finished: bool = True,
    answer: list[dict[str, Any]] | None = None,
) -> int:
    """An earlier question's row, with its words still in it."""
    (row,) = run(
        planted.database_url,
        "INSERT INTO lead_questions (person_id, asked_at, question, answer, finished_at, failure) "
        "VALUES (:person, now() - make_interval(secs => :ago), 'An earlier question', "
        "CASE WHEN :answered THEN CAST(:answer AS jsonb) END, "
        "CASE WHEN :finished THEN now() END, CAST(:failure AS text)) RETURNING id",
        person=reader.id,
        ago=seconds_ago,
        answered=finished and failure is None,
        answer=json.dumps(answer or [{"text": "An earlier answer"}]),
        finished=finished,
        failure=failure,
    )
    question_id: int = row.id
    return question_id


def question_rows(planted: Planted, reader: Reader) -> list[Any]:
    """All that is kept of a person's questions, oldest first."""
    return run(
        planted.database_url,
        "SELECT id, question, answer, about_posting_id, finished_at IS NOT NULL AS finished, "
        "failure FROM lead_questions WHERE person_id = :person ORDER BY id",
        person=reader.id,
    )
