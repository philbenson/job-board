"""A note beside a job with every part of it filled, and writing one as a person does."""

from typing import Any

from planted_leads import Planted, Reader, client_for

RATING = {
    "score": 4.1,
    "given_by": 1_200,
    "whose": "Workplace Reviews",
    "url": "https://reviews.example.com/quillfeather",
}
FORM = {
    "questions": ["Why a harbour?", "What have you repaired?"],
    "written_answers": 2,
    "long_answers": 1,
    "read_on": "2026-10-03",
}
A_LINK = {"name": "The harbour's own page", "url": "https://harbour.example.com/?a=b#c"}
NOTHING: dict[str, Any] = {
    "note": None,
    "own_fit": None,
    "still_weighing": None,
    "pay_to_ask": None,
    "pay_asked": None,
    "posted_pay_low": None,
    "posted_pay_high": None,
    "office_days": None,
    "must_move": None,
    "agency": None,
    "technologies": None,
    "workplace_rating": None,
    "application_form": None,
    "further_links": None,
}
EVERYTHING: dict[str, Any] = {
    "note": "Ask about the tide.\n\n\tAnd the crane.",
    "own_fit": 4,
    "still_weighing": "Waiting to hear about the move.",
    "pay_to_ask": 175_000,
    "pay_asked": 170_000,
    "posted_pay_low": 150_000,
    "posted_pay_high": 180_000,
    "office_days": 3,
    "must_move": False,
    "agency": "Saltmarsh Search",
    "technologies": "Go, PostgreSQL",
    "workplace_rating": RATING,
    "application_form": FORM,
    "further_links": [A_LINK],
}


async def keep_note(planted: Planted, reader: Reader, posting: int, **said: Any) -> None:
    """What is not said is said to be nothing."""
    async with client_for(planted.database_url) as client:
        answer = await client.put(
            f"/leads/{posting}/note", json={**NOTHING, **said}, headers=reader.headers
        )
    assert answer.status_code == 200, answer.text
