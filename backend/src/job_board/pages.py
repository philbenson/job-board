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
from starlette.datastructures import MutableHeaders
from starlette.responses import Response
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from job_board.app import create_app
from job_board.settings import PAGES_REFUSAL, Settings

API_PREFIX = "/api"
# The build puts a hash of each file's content in its name under here, so a
# changed file has a new name and an old one can be kept.
HASHED_FILES = "assets/"
KEEP_A_YEAR = "public, max-age=31536000, immutable"
# Kept, but checked with the service before each use: every page that does not say
# otherwise, index.html above all, which names the hashed files.
CHECK_EACH_TIME = "no-cache"
# The API's answers hold what a person wrote, and a shared computer's disk would
# keep them after a sign-out.
KEEP_NOWHERE = "no-store"
SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",  # no other site may show the pages inside its own
    # A browser that has seen this over https asks over nothing else for a year,
    # so a network in between cannot answer with a sign-in page of its own. Over
    # plain http, as on this computer, browsers ignore it.
    "Strict-Transport-Security": "max-age=31536000",
}


class SafeAnswers:
    """Puts the safe headers on every answer, and how long to keep it where the answer is silent.

    It changes only the message that starts an answer and passes each piece of
    the body on as it comes, so a streamed answer still streams. A scope that
    is not a request goes through untouched.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        of_the_api = scope["path"].startswith(f"{API_PREFIX}/")

        async def send_safely(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(SAFE_HEADERS)
                headers.setdefault("Cache-Control", KEEP_NOWHERE if of_the_api else CHECK_EACH_TIME)
            await send(message)

        await self.app(scope, receive, send_safely)


class Site(Starlette):
    """An application whose every answer is a safe one.

    Starlette answers a failure nothing caught from outside the middleware it
    is given, so the wrapper goes around the whole stack instead.
    """

    def build_middleware_stack(self) -> ASGIApp:
        return SafeAnswers(super().build_middleware_stack())


class Pages(StaticFiles):
    """The files of the front end's build, those with a hash in their name kept for a year.

    A path that names no file is not found: the front end has one page and no
    addresses of its own past it, so index.html answers only for ``/``.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if path.startswith(HASHED_FILES):
            response.headers["Cache-Control"] = KEEP_A_YEAR
        return response


def create_site(settings: Settings | None = None) -> Site:
    """Build the application that serves the pages at ``/`` and the API under ``/api``.

    With no settings it reads them from the environment, which is how
    ``uvicorn job_board.pages:create_site --factory`` calls it. It refuses to
    start without ``PAGES_DIRECTORY``, which the API alone does not need.
    """
    resolved = settings if settings is not None else Settings()
    if resolved.pages_directory is None:
        raise ValueError(PAGES_REFUSAL)
    # A script on the pages' own origin could act as whoever is signed in there.
    api = create_app(resolved, routes_page=False)

    @asynccontextmanager
    async def lifespan(_site: Starlette) -> AsyncIterator[None]:
        # Starlette runs only the outermost application's lifespan. The API
        # opens its database engine in its own, so it is entered here.
        async with api.router.lifespan_context(api):
            yield

    pages = Pages(directory=resolved.pages_directory, html=True)
    return Site(routes=[Mount(API_PREFIX, api), Mount("/", pages)], lifespan=lifespan)
