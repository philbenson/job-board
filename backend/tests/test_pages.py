"""The service with its pages: the built front end at ``/`` and the API under ``/api``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from session_tokens import claims, signed
from settings_for_tests import make_settings
from starlette.applications import Starlette

from job_board.app import create_app
from job_board.body_limit import LARGEST_BODY_BYTES
from job_board.pages import create_site

INDEX = "<!doctype html><title>Job board</title><div id='root'></div>"
SCRIPT = "/assets/index-Ab12Cd34.js"
ONE_YEAR = "public, max-age=31536000, immutable"
SAFE_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
    "x-frame-options": "DENY",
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


async def test_the_interactive_documentation_loads_its_description_under_the_prefix(
    pages: Path,
) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        documentation = await client.get("/api/docs")
        description = await client.get("/api/openapi.json")

    assert "'/api/openapi.json'" in documentation.text
    assert "/health" in description.json()["paths"]
    assert description.json()["servers"] == [{"url": "/api"}]  # where its "try it" calls go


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


async def test_every_page_carries_the_safe_headers(pages: Path) -> None:
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        answers = [await client.get(path) for path in ("/", SCRIPT, "/icon.svg")]

    for answer in answers:
        assert {name: answer.headers.get(name) for name in SAFE_HEADERS} == SAFE_HEADERS


@pytest.mark.parametrize(
    "path",
    ["/profile", "/api", "/assets", "/assets/index-gone.js", "/%2e%2e/outside.txt", "/health"],
)
async def test_a_path_with_no_page_is_not_found_and_never_kept(pages: Path, path: str) -> None:
    # The front end has no addresses of its own past "/", so nothing else answers with it.
    site = create_site(make_settings(pages_directory=str(pages)))

    async with browsing(site) as client:
        answer = await client.get(path)

    assert answer.status_code == 404
    assert "immutable" not in answer.headers.get("cache-control", "")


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
