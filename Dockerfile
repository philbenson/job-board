# The whole web service in one image: the front end's pages at / and the API
# under /api, from one address. Build it from the repository root:
#
#   docker build --build-arg VITE_CLERK_PUBLISHABLE_KEY=pk_... -t job-board .
#
# The same image migrates a database, with `alembic upgrade head` as its command.
# The settings are read when the container starts. Two are in the image already:
# the publishable key, written into the pages, and PAGES_DIRECTORY, the folder
# they are in.
#
# Each base image is named by its tag, for the reader, and its digest, which is
# what is used: a tag is rebuilt when Debian updates, and the host must build
# from what the tests ran on. So a security update takes a commit here, with the
# digest `docker buildx imagetools inspect <image>:<tag>` prints. Python's is
# written twice and must match.

FROM node:24.24.0-trixie-slim@sha256:dba4ec110a0d6a2f5c030319586a231e634325e344b80577e25f9cbf303aa6f7 AS pages
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Not a secret: Clerk's publishable key is written into the JavaScript every
# visitor downloads. It says which Clerk application the pages sign in to.
# Built without it, the pages say that sign-in is not set up. Docker's build
# check warns about it, going by the word KEY in the name.
ARG VITE_CLERK_PUBLISHABLE_KEY=""
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.11.4@sha256:5164bf84e7b4e2e08ce0b4c66b4a8c996a286e6959f72ac5c6e0a3c80e8cb04a AS uv

FROM python:3.14.11-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS service
COPY --from=uv /uv /usr/local/bin/uv
# The final stage starts from this same Python, so the environment made here
# works there unchanged. Copied rather than linked files leave the cache behind.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
WORKDIR /build
COPY backend/.python-version backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
COPY backend/src/ src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

FROM python:3.14.11-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e
# A fixed number, so a host can require it. The account owns nothing, has no
# home and no shell, and every file below belongs to root: the service can read
# its own code and never rewrite it.
RUN groupadd --gid 10001 job-board \
    && useradd --uid 10001 --gid job-board --no-create-home \
        --home-dir /nonexistent --shell /usr/sbin/nologin job-board
WORKDIR /app
COPY --from=service /app/.venv/ .venv/
COPY backend/alembic.ini ./
COPY backend/migrations/ migrations/
COPY --from=pages /build/dist/ pages/
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PAGES_DIRECTORY=/app/pages
USER 10001:10001
EXPOSE 10000
# - exec makes uvicorn the container's first process, so it gets the signal to
#   stop itself; a shell in front of it would not pass the signal on.
# - The host says which port to listen on; 10000 is Render's own default.
# - One worker: the runs that ask a model, the turns for reading a resume and for
#   previewing title filters, and the limits on model key checks each live in one
#   process's memory.
# - No header from a proxy is believed. Render's documentation does not say which
#   it sets (read on 2026-12-24), and nothing in the service reads a visitor's
#   address or scheme.
# - Requests in flight get 30 seconds to finish when the host says stop, longer
#   than any takes but one that waits on a slow store, an upload or a removal,
#   which is cut and can be asked for again. render.yaml adds up what follows that
#   wait.
# - No --limit-concurrency. Past it uvicorn answers everyone 503, the host's health
#   check too, and it counts a connection that has sent half a header, which nothing
#   ends. So it would let fewer held connections shut the service than the limit on
#   open files does. The service itself ends a body that stops arriving
#   (backend/src/job_board/body_limit.py), but not a resume's, which only a
#   signed-in person can send. Nothing ends a connection that goes on sending a
#   body slowly after its answer, such as a 401 or a 413.
CMD ["/bin/sh", "-c", "exec uvicorn job_board.pages:create_site --factory --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1 --no-proxy-headers --timeout-graceful-shutdown 30"]
