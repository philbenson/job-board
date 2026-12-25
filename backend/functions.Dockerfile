# The scheduled functions' image: the dispatch and the scoring run, on AWS Lambda.
# Each function names its own handler when it is deployed, so the image names none:
# job_board.functions.dispatch.handler or job_board.functions.scoring.handler.
#
#   docker buildx build --platform linux/arm64 --provenance=false \
#     -f functions.Dockerfile -t job-board-functions .
#
# --provenance=false leaves out Docker's build records. An image has to be built so
# to work on Lambda, says AWS's page on Python images (read on 2026-12-25).

# Both images are pinned by digest: the same commit builds on the same base. The
# tag beside a digest is for people; the digest is what is fetched. So a security
# update takes a commit here. docs/deploying.md, under Updating the base images,
# says how to look for one.
FROM ghcr.io/astral-sh/uv:0.11.4@sha256:5164bf84e7b4e2e08ce0b4c66b4a8c996a286e6959f72ac5c6e0a3c80e8cb04a AS uv

# Named once, since what one of the two stages below installs has to work in the
# other.
FROM public.ecr.aws/lambda/python:3.14.2026.12.17.14-arm64@sha256:37252656269390310fdb4577c3ff9033c0b75d77b050c0862c75577e22e31ff0 AS python

FROM python AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
# The lock file's own versions and hashes, without the development tools. --locked
# fails the build when the lock file is behind pyproject.toml.
RUN uv export --locked --no-emit-project --no-dev --no-python-downloads -o requirements.txt \
    && uv pip install --require-hashes --no-cache --compile-bytecode \
        --target /build/installed -r requirements.txt

FROM python
# The PostgreSQL library brings its own OpenSSL, which looks for trusted certificates
# where this system keeps none: without this, sslrootcert=system trusts nobody.
ENV SSL_CERT_FILE=/etc/pki/tls/certs/ca-bundle.crt
COPY --from=dependencies /build/installed ${LAMBDA_TASK_ROOT}
COPY src/job_board ${LAMBDA_TASK_ROOT}/job_board
# Lambda mounts this folder read-only, so what is not compiled here is compiled again
# at every cold start.
RUN python -m compileall -q ${LAMBDA_TASK_ROOT}/job_board
