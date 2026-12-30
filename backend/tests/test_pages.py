"""The service with its pages: the built front end at ``/`` and the API under ``/api``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from session_tokens import claims, signed
from settings_for_tests import make_settings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import Message, Receive, Scope, Send

from job_board.app import create_app
from job_board.pages import SafeAnswers, Site, create_site
from job_board.web.body_limit import LARGEST_BODY_BYTES

INDEX = "<!doctype html><title>Job board</title><div id='root'></div>"
SCRIPT = "/assets/index-Ab12Cd34.js"
ONE_YEAR = "public, max-age=31536000, immutable"
SAFE_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
    "x-frame-options": "DENY",
    "strict-transport-security": "max-age=31536000",
}


@pytest.fixture
def pages(tmp_path: Path) -> Path:
    """A folder shaped like the front end's build, with a file beside it to steal."""
    folder = tmp_path / "pages"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(INDEX)
    (folder / "icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (folder / SCRIPT.removeprefix("/")).write_text("console.log('started')")
    (tmp_path / "outside.txt").write_text("not a page")
    return folder


@asynccontextmanager
async def browsing(site: Starlette) -> AsyncIterator[httpx.AsyncClient]:
    """A client of the running site: its lifespan entered, as uvicorn enters it."""
    async with site.router.lifespan_context(site):
        transport = httpx.ASGITransport(app=site)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


async def test_the_api_under_its_prefix_reaches_the_database(
    pages: Path, database_url: str
) -> None:
    # Starlette never runs a mounted application's own lifespan, and the engine
    # this route reads is made in it: a site that forgot to would fail here.
    site = create_site(make_settings(database_url=database_url, pages_directory=str(pages)))

    async with browsing(site) as client:
        answer = await client.get("/api/health")

    assert (answer.status_code, answer.json()) == (200, {"status": "ok", "database": "ok"})


async def test_a_signed_in_route_refuses_and_answers_under_the_prefix(
    pages: Path, migrated_database_url: str
) -> None:
    site = create_site(
        make_settings(database_url=migrated_database_url, pages_directory=str(pages))
    )
    token = signed(claims(sub="user_2pPagesPerson000000000000"))

    async with browsing(site) as client:
        refused = await client.get("/api/me")
        answered = await client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert refused.status_code == 401
    assert answered.status_code == 200


async def test_the_body_cap_and_the_upload_it_lets_through_hold_under_the_prefix(
    pages: Path,
) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))
    over = b"x" * (LARGEST_BODY_BYTES + 1)

    async with browsing(site) as client:
        capped = await client.put("/api/model-key", content=over)
        upload = await client.put("/api/resume", content=over)

    assert capped.status_code == 413
    assert upload.status_code == 401  # past the cap, to the route, which asks who sent it


async def test_nothing_under_the_prefix_loads_a_script(pages: Path) -> None:
    # A script on the page's own origin can read what the sign-in keeps there and
    # call the API as whoever is signed in, and FastAPI's pages about the routes
    # load theirs from another company's network.
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        documentation = [
            await client.get(path)
            for path in ("/api/docs", "/api/docs/oauth2-redirect", "/api/redoc")
        ]
        description = await client.get("/api/openapi.json")

    assert [answer.status_code for answer in documentation] == [404, 404, 404]
    assert not any("<script" in answer.text for answer in documentation)
    assert "/health" in description.json()["paths"]
    assert description.json()["servers"] == [{"url": "/api"}]


async def test_the_api_alone_still_shows_its_routes_on_a_page() -> None:
    transport = httpx.ASGITransport(app=create_app(make_settings()))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        answer = await client.get("/docs")

    assert answer.status_code == 200
    assert "'/openapi.json'" in answer.text


async def test_the_first_page_is_checked_for_a_new_version_on_every_visit(pages: Path) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        first = await client.get("/")
        again = await client.get("/", headers={"If-None-Match": first.headers["etag"]})

    assert (first.status_code, first.text) == (200, INDEX)
    assert first.headers["content-type"] == "text/html; charset=utf-8"
    assert again.status_code == 304
    for answer in (first, again):
        assert answer.headers["cache-control"] == "no-cache"


async def test_a_built_asset_is_kept_for_a_year_and_a_fixed_name_is_not(pages: Path) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        script = await client.get(SCRIPT)
        icon = await client.get("/icon.svg")

    assert (script.status_code, script.headers["cache-control"]) == (200, ONE_YEAR)
    assert (icon.status_code, icon.headers["cache-control"]) == (200, "no-cache")


@pytest.mark.parametrize(
    ("path", "status", "kept"),
    [
        ("/", 200, "no-cache"),
        (SCRIPT, 200, ONE_YEAR),
        ("/icon.svg", 200, "no-cache"),
        ("/gone", 404, "no-cache"),
        # What the API says of a person stays off the disk of a shared computer.
        ("/api/openapi.json", 200, "no-store"),
        ("/api/me", 401, "no-store"),
        ("/api/nowhere", 404, "no-store"),
    ],
)
async def test_every_answer_carries_the_safe_headers(
    pages: Path, path: str, status: int, kept: str
) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        answer = await client.get(path)

    assert answer.status_code == status
    assert {name: answer.headers.get(name) for name in SAFE_HEADERS} == SAFE_HEADERS
    assert answer.headers.get("cache-control") == kept


async def test_an_answer_to_a_failure_nothing_caught_carries_them_too() -> None:
    def broken(_request: Request) -> Response:
        raise RuntimeError("broken on purpose")

    transport = httpx.ASGITransport(
        app=Site(routes=[Route("/", broken)]), raise_app_exceptions=False
    )
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        answer = await client.get("/")

    assert answer.status_code == 500
    assert {name: answer.headers.get(name) for name in SAFE_HEADERS} == SAFE_HEADERS
    assert answer.headers.get("cache-control") == "no-cache"


async def test_an_answer_that_says_how_long_to_keep_it_is_believed() -> None:
    def private(_request: Request) -> Response:
        return PlainTextResponse("yours", headers={"Cache-Control": "private"})

    transport = httpx.ASGITransport(app=Site(routes=[Route("/", private)]))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        answer = await client.get("/")

    assert answer.headers.get_list("cache-control") == ["private"]
    assert answer.headers.get("x-frame-options") == "DENY"


async def test_a_streamed_answer_goes_out_piece_by_piece() -> None:
    sent: list[Message] = []
    seen_before_the_second_piece: list[bytes] = []

    async def streaming(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"one", "more_body": True})
        seen_before_the_second_piece.extend(m["body"] for m in sent if "body" in m)
        await send({"type": "http.response.body", "body": b"two", "more_body": False})

    async def receive() -> Message:
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    await SafeAnswers(streaming)({"type": "http", "path": "/"}, receive, send)

    assert seen_before_the_second_piece == [b"one"]
    assert [(m["body"], m["more_body"]) for m in sent[1:]] == [(b"one", True), (b"two", False)]
    assert (b"x-frame-options", b"DENY") in sent[0]["headers"]


@pytest.mark.parametrize("kind", ["lifespan", "websocket"])
async def test_what_is_not_a_request_passes_through_untouched(kind: str) -> None:
    reached: list[tuple[Scope, Receive, Send]] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        reached.append((scope, receive, send))

    async def receive() -> Message:
        return {"type": f"{kind}.connect"}

    async def send(_message: Message) -> None:
        return None

    scope: Scope = {"type": kind}
    await SafeAnswers(inner)(scope, receive, send)

    assert reached == [(scope, receive, send)]


@pytest.mark.parametrize(
    "path",
    ["/profile", "/api", "/assets", "/assets/index-gone.js", "/%2e%2e/outside.txt", "/health"],
)
async def test_a_path_with_no_page_is_not_found_and_is_asked_for_again_each_time(
    pages: Path, path: str
) -> None:
    # The front end has no addresses of its own past "/", so nothing else answers with it.
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        answer = await client.get(path)

    assert answer.status_code == 404
    assert answer.headers.get("cache-control") == "no-cache"


async def test_an_unknown_path_under_the_prefix_gets_the_api_s_own_answer(pages: Path) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        answer = await client.get("/api/nowhere")

    assert (answer.status_code, answer.json()) == (404, {"detail": "Not Found"})


async def test_the_service_without_pages_keeps_its_routes_where_they_were(
    database_url: str,
) -> None:
    app = create_app(make_settings(database_url=database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            health = await client.get("/health")
            page = await client.get("/")

    assert (health.status_code, page.status_code) == (200, 404)


def test_the_site_refuses_to_start_without_the_folder_of_its_pages() -> None:
    with pytest.raises(ValueError, match="PAGES_DIRECTORY"):
        create_site(make_settings())
