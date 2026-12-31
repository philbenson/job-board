"""The web service: its routes, what they share, and what starts and stops with it."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from job_board.briefs import routes as brief_routes
from job_board.database import make_engine, make_sessionmaker
from job_board.deletion import routes as deletion_routes
from job_board.environment_refusal import RefusedEnvironment, refused_settings
from job_board.interview import routes as interview_routes
from job_board.interview.graph import build_interview_graph
from job_board.interview.saver import interview_saver, saver_pool
from job_board.job_notes import document_routes as job_document_routes
from job_board.job_notes import routes as job_note_routes
from job_board.leads import routes as lead_routes
from job_board.leads import star_routes, weight_routes
from job_board.leads.search_turns import SearchTurns
from job_board.links import routes as links_routes
from job_board.logging_setup import configure_logging
from job_board.marks import routes as marks_routes
from job_board.marks import standing_routes
from job_board.marks import update_routes as mark_update_routes
from job_board.model_key import routes as model_key_routes
from job_board.model_key.check_limits import CheckLimits
from job_board.model_runs.tasks import ModelRuns
from job_board.own_jobs import routes as own_job_routes
from job_board.process_memory import close_own_memory
from job_board.profiles import routes as profile_routes
from job_board.provider_choice import routes as provider_choice_routes
from job_board.questions import routes as question_routes
from job_board.resumes import routes as resume_routes
from job_board.resumes import text_routes as resume_text_routes
from job_board.resumes.text_reading import ResumeTextReader
from job_board.settings import Settings
from job_board.tailoring import routes as tailoring_routes
from job_board.title_filters import routes as filter_routes
from job_board.title_filters.preview_turns import PreviewTurns
from job_board.usage import routes as usage_routes
from job_board.web import health, me
from job_board.web.body_limit import BodyLimit
from job_board.web.invalid_requests import answer_refused_requests
from job_board.web.unreadable_stored_data import keep_stored_text_unlogged
from job_board.web.writes_after_deletion import answer_writes_after_deletion


def create_app(settings: Settings | None = None, *, routes_page: bool = True) -> FastAPI:
    """``routes_page`` serves FastAPI's pages about the routes, ``/docs`` and
    ``/redoc``. Their scripts come from another company's network, in whatever
    version it holds, so they are left out where people sign in. The description
    they show, ``/openapi.json``, is served either way.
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
        pool = saver_pool(resolved.database_url.get_secret_value())
        await pool.open()
        saver = interview_saver(pool)
        app.state.interview_saver = saver
        app.state.interview_graph = build_interview_graph(saver)
        try:
            yield
        finally:
            runs: ModelRuns = app.state.model_runs
            await runs.stop()  # first, since each run still writes how it ended
            await pool.close()
            await asyncio.gather(*app.state.database_probe.asking, return_exceptions=True)
            await engine.dispose()

    app = FastAPI(
        title="Job board",
        lifespan=lifespan,
        docs_url="/docs" if routes_page else None,
        redoc_url="/redoc" if routes_page else None,
    )
    app.state.settings = resolved
    # Each of these limits holds for one worker process alone.
    app.state.check_limits = CheckLimits()
    app.state.resume_text_reader = ResumeTextReader()
    app.state.preview_turns = PreviewTurns()
    app.state.search_turns = SearchTurns()

    app.state.model_runs = ModelRuns()
    app.state.database_probe = health.DatabaseProbe()
    app.add_middleware(BodyLimit)
    answer_refused_requests(app)
    answer_writes_after_deletion(app)
    keep_stored_text_unlogged(app)
    app.include_router(brief_routes.router)
    app.include_router(deletion_routes.router)
    app.include_router(filter_routes.router)
    app.include_router(health.router)
    app.include_router(interview_routes.router)
    app.include_router(job_note_routes.router)
    app.include_router(job_document_routes.router)
    app.include_router(weight_routes.router)
    app.include_router(lead_routes.router)
    app.include_router(links_routes.router)
    app.include_router(marks_routes.router)
    app.include_router(mark_update_routes.router)
    app.include_router(me.router)
    app.include_router(model_key_routes.router)
    app.include_router(own_job_routes.router)
    app.include_router(provider_choice_routes.router)
    app.include_router(profile_routes.router)
    app.include_router(question_routes.router)
    app.include_router(resume_routes.router)
    app.include_router(resume_text_routes.router)
    app.include_router(standing_routes.router)
    app.include_router(star_routes.router)
    app.include_router(tailoring_routes.router)
    app.include_router(usage_routes.router)
    return app
