"""The front end's pages and the API at one address, as the deployed service runs.

Invariant: every path under ``/api`` belongs to the API and every other path to
the built front end, so a browser sends each request to the address its page
came from. The development server makes the same arrangement. Served this way,
the API's own routes are unchanged; ``job_board.app:create_app`` still serves
them alone, at the root.

The headers say nothing about which scripts a page may run. A content security
policy would have to list the addresses the sign-in scripts load from, and one
written without a live sign-in to check it against could lock everyone out.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from job_board.app import create_app
from job_board.settings import PAGES_REFUSAL, Settings

API_PREFIX = "/api"
# The build puts a hash of each file's content in its name under here, so a
# changed file has a new name and an old one can be kept.
HASHED_FILES = "assets/"
KEEP_A_YEAR = "public, max-age=31536000, immutable"
# Kept, but checked with the service before each use: a fixed name whose
# content changes with a deploy, index.html above all, which names the hashed files.
CHECK_EACH_TIME = "no-cache"
SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",  # no other site may show the pages inside its own
}


class Pages(StaticFiles):
    """The files of the front end's build, each with how long to keep it and the safe headers.

    A path that names no file is not found: the front end has one page and no
    addresses of its own past it, so index.html answers only for ``/``.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(SAFE_HEADERS)
        response.headers["Cache-Control"] = (
            KEEP_A_YEAR if path.startswith(HASHED_FILES) else CHECK_EACH_TIME
        )
        return response


def create_site(settings: Settings | None = None) -> Starlette:
    """Build the application that serves the pages at ``/`` and the API under ``/api``.

    With no settings it reads them from the environment, which is how
    ``uvicorn job_board.pages:create_site --factory`` calls it. It refuses to
    start without ``PAGES_DIRECTORY``, which the API alone does not need.
    """
    resolved = settings if settings is not None else Settings()
    if resolved.pages_directory is None:
        raise ValueError(PAGES_REFUSAL)
    api = create_app(resolved)

    @asynccontextmanager
    async def lifespan(_site: Starlette) -> AsyncIterator[None]:
        # Starlette runs only the outermost application's lifespan. The API
        # opens its database engine in its own, so it is entered here.
        async with api.router.lifespan_context(api):
            yield

    pages = Pages(directory=resolved.pages_directory, html=True)
    return Starlette(routes=[Mount(API_PREFIX, api), Mount("/", pages)], lifespan=lifespan)
