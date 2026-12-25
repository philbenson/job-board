"""The web service: its routes, what they share, and what starts and stops with it."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from job_board import deletion, health, lead_weights, leads, me, profiles, standing, stars
from job_board.body_limit import BodyLimit
from job_board.briefs import routes as brief_routes
from job_board.database import make_engine, make_sessionmaker
from job_board.environment_refusal import RefusedEnvironment, refused_settings
from job_board.interview import routes as interview_routes
from job_board.interview.graph import build_interview_graph
from job_board.interview.saver import interview_saver, saver_pool
from job_board.late_writes import answer_late_writes
from job_board.links import routes as links_routes
from job_board.logging_setup import configure_logging
from job_board.marks import routes as marks_routes
from job_board.marks import update_routes as mark_update_routes
from job_board.model_key import providers_route as model_providers_route
from job_board.model_key import routes as model_key_routes
from job_board.model_key.check_limits import CheckLimits
from job_board.model_runs import ModelRuns
from job_board.process_memory import close_own_memory
from job_board.questions import routes as question_routes
from job_board.resumes import routes as resume_routes
from job_board.resumes import text_routes as resume_text_routes
from job_board.resumes.store import open_store
from job_board.resumes.text_reading import ResumeTextReader
from job_board.search_turns import SearchTurns
from job_board.settings import Settings
from job_board.tailoring import routes as tailoring_routes
from job_board.title_filters import routes as filter_routes
from job_board.title_filters.preview_turns import PreviewTurns
from job_board.unreadable_documents import log_unreadable_documents_without_their_words
from job_board.usage import routes as usage_routes
from job_board.validation_answers import answer_refused_requests


def create_app(settings: Settings | None = None, *, routes_page: bool = True) -> FastAPI:
    """Build the application.

    With no settings it reads them from the environment, which is how
    ``uvicorn job_board.app:create_app --factory`` calls it. The database
    engine and its session maker live exactly as long as the application:
    created at startup, disposed of at shutdown. So do the interview saver's
    pool and the graph compiled over it, and the resume store's client, when
    the settings name a store. Shutdown first ends the runs in flight
    that ask a model, which still write what they have and how they ended.

    ``routes_page`` serves FastAPI's pages about the routes, ``/docs`` and
    ``/redoc``. Their scripts come from another company's network, in whatever
    version it holds, so they are left out where people sign in. The description
    they show, ``/openapi.json``, is served either way.

    It refuses, before reading the settings, while any setting is on that could
    carry a person's text out (see ``environment_refusal``), raising
    ``RefusedEnvironment`` after logging each by name.
    """
    configure_logging()
    refused = refused_settings()
    if refused:
        raise RefusedEnvironment(refused)
    resolved = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        close_own_memory()  # before any program is started beside it
        engine = make_engine(resolved.database_url.get_secret_value())
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        store = open_store(resolved.resume_storage())
        app.state.resume_store = store
        pool = saver_pool(resolved.database_url.get_secret_value())
        await pool.open()
        saver = interview_saver(pool)
        app.state.interview_saver = saver
        app.state.interview_graph = build_interview_graph(saver)
        try:
            yield
        finally:
            runs: ModelRuns = app.state.model_runs
            await runs.stop()
            await pool.close()
            if store is not None:
                store.close()
            await asyncio.gather(*app.state.health_probes, return_exceptions=True)
            await engine.dispose()

    app = FastAPI(
        title="Job board",
        lifespan=lifespan,
        docs_url="/docs" if routes_page else None,
        redoc_url="/redoc" if routes_page else None,
    )
    app.state.settings = resolved
    app.state.check_limits = CheckLimits()
    # One per worker process, so each worker reads one resume's text at a time.
    app.state.resume_text_reader = ResumeTextReader()
    app.state.preview_turns = PreviewTurns()  # one per worker process too
    app.state.search_turns = SearchTurns()  # and this
    app.state.model_runs = ModelRuns()
    app.state.health_probes = set()
    app.add_middleware(BodyLimit)
    answer_refused_requests(app)
    answer_late_writes(app)
    log_unreadable_documents_without_their_words(app)
    app.include_router(brief_routes.router)
    app.include_router(deletion.router)
    app.include_router(filter_routes.router)
    app.include_router(health.router)
    app.include_router(interview_routes.router)
    app.include_router(lead_weights.router)
    app.include_router(leads.router)
    app.include_router(links_routes.router)
    app.include_router(marks_routes.router)
    app.include_router(mark_update_routes.router)
    app.include_router(me.router)
    app.include_router(model_key_routes.router)
    app.include_router(model_providers_route.router)
    app.include_router(profiles.router)
    app.include_router(question_routes.router)
    app.include_router(resume_routes.router)
    app.include_router(resume_text_routes.router)
    app.include_router(standing.router)
    app.include_router(stars.router)
    app.include_router(tailoring_routes.router)
    app.include_router(usage_routes.router)
    return app
