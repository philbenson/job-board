"""People, postings and their scores, planted for a test of what a person does with their leads."""

import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from session_tokens import claims, signed
from settings_for_tests import make_settings
from sqlalchemy import create_engine, text

from job_board.app import create_app

START = datetime(2026, 9, 1, 12, tzinfo=UTC)
LATER = START + timedelta(days=1)


@asynccontextmanager
async def client_for(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings(database_url=database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@dataclass(frozen=True)
class Reader:
    id: int
    headers: dict[str, str]


class Planted:
    """The people, postings and scores one test adds, all removed after it.

    The rows it adds to ``settings_boards`` stay, so a test that plants a posting with
    ``named=False`` gives it a board that no other test uses.
    """

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = create_engine(database_url)
        self.people: list[int] = []
        self.postings: list[int] = []

    def _one(self, sql: str, **values: Any) -> int:
        with self.engine.begin() as connection:
            found: int = connection.execute(text(sql), values).scalar_one()
        return found

    def person(self, profile: dict[str, Any] | None = None) -> Reader:
        clerk_user_id = f"user_{secrets.token_hex(12)}"
        person_id = self._one(
            "INSERT INTO people (clerk_user_id) VALUES (:user) RETURNING id", user=clerk_user_id
        )
        self.people.append(person_id)
        if profile is not None:
            self._one(
                "INSERT INTO profiles (person_id, document) "
                "VALUES (:person, CAST(:document AS jsonb)) RETURNING person_id",
                person=person_id,
                document=json.dumps(profile),
            )
        token = signed(claims(sub=clerk_user_id))
        return Reader(person_id, {"Authorization": f"Bearer {token}"})

    def posting(
        self,
        *,
        title: str = "Staff Engineer",
        company: str | None = "Example Co",
        board: str = "example",
        location: str | None = "Remote",
        url: str = "https://boards.example.com/jobs/1",
        workplace: str | None = None,
        published: datetime | None = START,
        seen: datetime = START,
        closed: bool = False,
        source: str = "greenhouse",
        named: bool = True,
        owner: Reader | None = None,
        content: str | None = "<p>Build the platform.</p>",
    ) -> int:
        """``named`` says whether the settings name its board. A job of the ``owner``'s own is
        on no board, whatever is said of one.
        """
        if owner is not None:
            source, board, named = "own", "", False
        posting_id = self._one(
            "WITH named AS (INSERT INTO settings_boards (source, board) "
            "SELECT :source, :board WHERE :named ON CONFLICT DO NOTHING) "
            "INSERT INTO postings (source, board, person_id, external_id, title, company_name, "
            "location, url, content_html, workplace, first_published_at, source_updated_at, "
            "first_seen_at, last_seen_at, closed_at) VALUES (:source, :board, :owner, :external, "
            ":title, :company, :location, :url, :content, :workplace, :published, "
            ":seen, :seen, :seen, CASE WHEN :closed THEN now() END) RETURNING id",
            source=source,
            board=board,
            named=named,
            owner=None if owner is None else owner.id,
            external=str(secrets.randbelow(10**12)),
            title=title,
            company=company,
            location=location,
            url=url,
            content=content,
            workplace=workplace,
            published=published,
            seen=seen,
            closed=closed,
        )
        self.postings.append(posting_id)
        return posting_id

    def change(self, posting_id: int, **values: Any) -> None:
        """What a later run of the fetcher wrote over the posting."""
        columns = ", ".join(f"{name} = :{name}" for name in values)
        self._one(
            f"UPDATE postings SET {columns} WHERE id = :posting RETURNING id",
            posting=posting_id,
            **values,
        )

    def score(
        self,
        reader: Reader,
        posting_id: int,
        *,
        score: int | None = 3,
        reason: str | None = "A fair match.",
        outcome: str = "scored",
        scored_at: datetime = LATER,
        **details: Any,
    ) -> None:
        """One rating. With no ``details`` it holds a score and a reason alone."""
        columns = "".join(f", {name}" for name in details)
        values = "".join(f", :{name}" for name in details)
        self._one(
            "INSERT INTO scores (person_id, posting_id, outcome, score, reason, model, scored_at"
            f"{columns}) VALUES (:person, :posting, :outcome, :score, :reason, 'a-model', "
            f":scored_at{values}) RETURNING id",
            person=reader.id,
            posting=posting_id,
            outcome=outcome,
            score=score,
            reason=reason,
            scored_at=scored_at,
            **details,
        )

    def leads(self, reader: Reader, count: int) -> None:
        with self.engine.begin() as connection:
            planted = connection.execute(
                text(
                    "WITH named AS (INSERT INTO settings_boards (source, board) "
                    "VALUES ('greenhouse', 'many') ON CONFLICT DO NOTHING), "
                    "listed AS (INSERT INTO postings (source, board, external_id, title, "
                    "company_name, location, url, source_updated_at, first_seen_at, last_seen_at) "
                    "SELECT 'greenhouse', 'many', :these || n, 'Engineer ' || :these || n, "
                    "'Example Co', 'Remote', 'https://boards.example.com/jobs/1', "
                    ":seen, :seen, :seen FROM generate_series(1, :count) AS n RETURNING id), "
                    "rated AS (INSERT INTO scores (person_id, posting_id, outcome, score, reason, "
                    "model) SELECT :person, id, 'scored', 3, 'A fair match.', 'a-model' "
                    "FROM listed) SELECT id FROM listed"
                ),
                {
                    "these": f"{secrets.token_hex(4)}-",
                    "seen": START,
                    "count": count,
                    "person": reader.id,
                },
            )
            self.postings += planted.scalars()

    def link(self, reader: Reader, posting_id: int) -> None:
        """A live link of the person's to a posting already in the table."""
        self._one(
            "INSERT INTO pasted_links (person_id, source, board, external_id) "
            "SELECT :person, source, board, external_id FROM postings WHERE id = :posting "
            "RETURNING id",
            person=reader.id,
            posting=posting_id,
        )

    def take_back(self, reader: Reader) -> None:
        """What removing the person's one link does."""
        self._one(
            "UPDATE pasted_links SET removed_at = now() WHERE person_id = :person RETURNING id",
            person=reader.id,
        )

    def star(self, reader: Reader, posting_id: int) -> None:
        self._one(
            "INSERT INTO lead_stars (person_id, posting_id) VALUES (:person, :posting) "
            "RETURNING posting_id",
            person=reader.id,
            posting=posting_id,
        )

    def note(self, reader: Reader, posting_id: int, **said: Any) -> None:
        """What the person keeps beside the job, by the names of the table's columns."""
        values = {"person_id": reader.id, "posting_id": posting_id, **said}
        self._one(
            f"INSERT INTO job_notes ({', '.join(values)}) "
            f"VALUES ({', '.join(f':{name}' for name in values)}) RETURNING id",
            **values,
        )

    def document(self, reader: Reader, posting_id: int, **said: Any) -> int:
        """One that the person keeps beside the job, by the names of the table's columns."""
        values = {"kind": "notes", "title": "Tides", "text": "High at six.", **said}
        values |= {"person_id": reader.id, "posting_id": posting_id}
        return self._one(
            f"INSERT INTO job_documents ({', '.join(values)}) "
            f"VALUES ({', '.join(f':{name}' for name in values)}) RETURNING id",
            **values,
        )

    def form(self, posting_id: int, written: int | None, long: int | None) -> None:
        """What the fetcher read of the posting's application form; None twice is unknown."""
        self._one(
            "INSERT INTO posting_forms (posting_id, asked_at, written_answers, long_answers) "
            "VALUES (:posting, :asked, :written, :long) RETURNING posting_id",
            posting=posting_id,
            asked=LATER,
            written=written,
            long=long,
        )

    def keep(self, reader: Reader, posting_id: int, lead: dict[str, Any]) -> None:
        """A mark made when a lead was written as ``lead`` is."""
        self._one(
            "INSERT INTO lead_marks (person_id, posting_id, kind, lead) "
            "VALUES (:person, :posting, 'applied', CAST(:lead AS jsonb)) RETURNING id",
            person=reader.id,
            posting=posting_id,
            lead=json.dumps(lead),
        )

    def remove(self) -> None:
        # Each person's scores go with them, and each posting's with it.
        with self.engine.begin() as connection:
            connection.execute(
                text("DELETE FROM people WHERE id = ANY(:ids)"), {"ids": self.people}
            )
            connection.execute(
                text("DELETE FROM postings WHERE id = ANY(:ids)"), {"ids": self.postings}
            )
        self.engine.dispose()
