"""A local HTTP server that keeps data sets and takes traces as LangSmith's API does.

The real client is pointed at it, so the tests drive what the client really
sends while no request leaves the machine. It takes runs in plain batches, with
each mark posted alone, or, told to say so, both together as the parts of one
multipart request. It never offers the compressed form, so every request it
receives can be read.
"""

import json
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.parser import Parser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

BATCH_LIMITS = {
    "size_limit": 100,
    "size_limit_bytes": 20_000_000,
    "scale_up_nthreads_limit": 1,
    "scale_up_qsize_trigger": 1000,
    "scale_down_nempty_trigger": 4,
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _parts(content_type: str, raw: str) -> dict[str, Any]:
    """The JSON parts of a multipart body, by name: ``post.<run>``, ``post.<run>.inputs``…"""
    whole = Parser(policy=HTTP).parsestr(f"Content-Type: {content_type}\r\n\r\n{raw}")
    return {
        str(part.get_param("name", header="content-disposition")): json.loads(part.get_content())
        for part in whole.iter_parts()
    }


@dataclass
class Received:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    body: Any
    raw: str


@dataclass
class CannedLangSmith:
    """Its data sets and examples outlive a run, as an account's do."""

    url: str = ""
    multipart: bool = False  # whether it offers to take runs and marks as multipart
    # (method, path) to status. Marks are refused under /feedback however they come.
    refuse: dict[tuple[str, str], int] = field(default_factory=dict)
    received: list[Received] = field(default_factory=list)
    data_sets: dict[str, dict[str, Any]] = field(default_factory=dict)
    examples: dict[str, dict[str, Any]] = field(default_factory=dict)
    sessions: dict[str, dict[str, Any]] = field(default_factory=dict)
    runs: dict[str, dict[str, Any]] = field(default_factory=dict)
    feedback: list[dict[str, Any]] = field(default_factory=list)

    def sent(self, method: str, path: str) -> list[Received]:
        return [each for each in self.received if (each.method, each.path) == (method, path)]

    def everything_sent(self) -> str:
        return "\n".join(f"{each.headers} {each.raw}" for each in self.received)

    def _session(self, body: dict[str, Any], session_id: str) -> dict[str, Any]:
        held = self.sessions.setdefault(
            session_id, {"tenant_id": str(uuid.uuid4()), "reference_dataset_id": None}
        )
        held.update({name: value for name, value in body.items() if value is not None})
        return held

    def _data_set(self, body: dict[str, Any]) -> dict[str, Any]:
        made = {"id": str(uuid.uuid4()), "created_at": _now(), **body}
        self.data_sets[made["id"]] = made
        return made

    def _example(self, body: dict[str, Any]) -> dict[str, Any]:
        example_id = str(body.get("id") or uuid.uuid4())
        held = self.examples.setdefault(example_id, {"id": example_id, "created_at": _now()})
        held.update(body, modified_at=_now())
        return held

    def _take_parts(self, parts: dict[str, Any]) -> tuple[int, Any]:
        refused = self.refuse.get(("POST", "/feedback"))
        if refused is not None and any(name.startswith("feedback.") for name in parts):
            return refused, {"detail": "refused in a test"}
        for name, body in parts.items():
            kind, held_id, *field_name = name.split(".")
            if kind == "feedback":
                self.feedback.append(body)
            else:
                run = self.runs.setdefault(held_id, {})
                run.update({field_name[0]: body} if field_name else body)
        return 202, {}

    def answer(self, request: Received) -> tuple[int, Any]:
        self.received.append(request)
        body, query = request.body, request.query
        if (status := self.refuse.get((request.method, request.path))) is not None:
            return status, {"detail": "refused in a test"}
        match request.method, request.path.strip("/").split("/"):
            case "GET", ["info"]:
                limits = {**BATCH_LIMITS, "use_multipart_endpoint": self.multipart}
                return 200, {"version": "0.14.0", "batch_ingest_config": limits}
            case "GET", ["datasets"]:
                names = query.get("name", [])
                return 200, [each for each in self.data_sets.values() if each["name"] in names]
            case "POST", ["datasets"]:
                return 200, self._data_set(body)
            case "GET", ["examples"]:
                wanted = query["dataset"][0]
                held = [each for each in self.examples.values() if each["dataset_id"] == wanted]
                start, limit = int(query["offset"][0]), int(query["limit"][0])
                return 200, held[start : start + limit]
            case (("POST" | "PATCH"), ["examples", "bulk"]):
                return 200, [self._example(each) for each in body]
            case "DELETE", ["examples"]:
                for example_id in query["example_ids"]:
                    del self.examples[example_id]
                return 200, {}
            case "GET", ["sessions"]:
                return 200, list(self.sessions.values())[:1]
            case "POST", ["sessions"]:
                return 200, self._session(body, body["id"])
            case "PATCH", ["sessions", session_id]:
                return 200, self._session(body, session_id)
            case "POST", ["runs", "batch"]:
                for run in [*body.get("post", []), *body.get("patch", [])]:
                    self.runs.setdefault(run["id"], {}).update(run)
                return 202, {}
            case "POST", ["runs", "multipart"]:
                return self._take_parts(body)
            case "POST", ["feedback"]:
                self.feedback.append(body)
                return 200, body
        return 404, {"detail": f"no canned answer for {request.method} {request.path}"}


@contextmanager
def canned_langsmith() -> Iterator[CannedLangSmith]:
    canned = CannedLangSmith()
    one_at_a_time = threading.Lock()  # the client sends from several threads

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _answer(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
            url = urlsplit(self.path)
            headers = {name.lower(): value for name, value in self.headers.items()}
            kind = headers.get("content-type", "")
            if kind.startswith("multipart/"):
                body: Any = _parts(kind, raw)
            else:
                body = json.loads(raw) if raw else None
            request = Received(self.command, url.path, parse_qs(url.query), headers, body, raw)
            with one_at_a_time:
                status, answer = canned.answer(request)
                encoded = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        do_GET = do_POST = do_PATCH = do_DELETE = _answer

        def log_message(self, format: str, *args: Any) -> None:
            pass  # the test's own output stays readable

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    canned.url = f"http://127.0.0.1:{server.server_address[1]}"
    # Its own wait is half a second, which each test would then spend on stopping it.
    waits = {"poll_interval": 0.01}
    thread = threading.Thread(target=server.serve_forever, kwargs=waits, daemon=True)
    thread.start()
    try:
        yield canned
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
