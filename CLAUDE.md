# job-board

## Build and test

Database, from the repository root: `docker compose up -d --wait db` (PostgreSQL 18 on `127.0.0.1:55432`).

Backend, from `backend/`:

- `uv sync` installs; `uv sync --locked` is what CI runs
- `uv run pytest` (needs the database; each run creates and drops its own)
- `uv run ruff check` and `uv run ruff format --check`
- `uv run mypy`
- `uv run alembic upgrade head`; `uv run alembic revision -m "<what changes>"` for a new migration
- `uv run uvicorn job_board.app:create_app --factory --reload` serves on port 8000
- `uv run python -m job_board.openapi_description` rewrites `backend/openapi.json` from the app's routes and models; a test fails while it is out of date
- `DATABASE_URL` takes the form `postgresql://user:password@host:port/database`. The service reads it or `backend/.env`; the tests read it or `backend/.env.example`, never `.env`
- The service also needs `CLERK_ISSUER`, `CLERK_JWT_KEY`, `CLERK_AUTHORIZED_PARTIES` and `MODEL_KEY_ENCRYPTION_KEY` (see `backend/.env.example`, which gives the command that makes the last) and refuses to start without them, or while any of the six tracing, header and log settings the scoring command refuses (below) is on; migrations need only `DATABASE_URL`, and the tests build their own values with a key each run generates
- Resume upload takes five optional settings, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` (see `backend/.env.example`): all five or none. Without them the service starts and the resume routes answer 503; with some but not all it refuses to start
- An upload reads the PDF's text in a child process, `python -I -m job_board.resumes.text_child`, which the service starts with an empty environment and limits on processor time and memory; macOS refuses the memory limit, so the tests of it run only on Linux, in CI
- The interview's turns run as tasks of the web service, after the route has answered: the tests wait on them with `InterviewRuns.settle()` and script the model through `tests/scripted_model.py`. The interviewer's steps live in the tables of LangGraph's PostgreSQL saver, which the migrations make; the service never calls the saver's `setup()`, and `tests/test_checkpoint_tables.py` fails when a saver upgrade would build them differently, so a new saver version needs its revision first
- `job_board/searches/` decides which postings are scored for a person: the title families are in `title_families.py` and the places it can read in `place_names.py`. To add either, add postings to `tests/search_examples.py` that it should keep and leave out. The rank of a lead reads places and companies through the same `places.py`, and the tables `CITIES` and `COMPANIES` in `tests/search_examples.py` hold the two to one reading
- `job_board/links/` reads a pasted job address (`addresses.py`) for its source, board and posting; nothing may ask for, store, log or answer back the address itself. A new form of address is a new `_Form` there, with the addresses it takes and refuses in `tests/test_link_addresses.py`
- `job_board/marks/` keeps the leads a person applied to or passed on, each with its lead as it stood, and the dated updates on an application (`updates.py`), whose stages are named there, in the table's check constraint, which needs a migration, and in `frontend/src/api/applicationUpdates.ts`. Which postings a mark covers is said once, by `marks_of_job` in `job_board/duplicates.py`, which the leads, the scoring and the pasted links all read. The interviewer is told the latest passes that have a reason (`marks/passes.py`), as data between `<passed>` tags, in the message that starts an interview
- `job_board/stars.py` stars a lead and takes the star away. Which postings a star covers is said once, by `stars_of_job` in `job_board/duplicates.py`, and `order` in `job_board/lead_search.py` puts the starred leads first in each order. Marking a job leaves its star where it is, so an undone mark brings the lead back starred
- `job_board/deletion.py` is `DELETE /me`: the resume's file first, then the person's row, and every other row of theirs with it. A new table that holds anything of a person references `people`, or a table that does, with `ON DELETE CASCADE`, and gets a row in `PLANTS` in `tests/test_deletion_reach.py`; a new column that does goes in such a table, never in a shared one. A new table or column that says nothing of any person is named in `SHARED` there. The tests fail until one or the other is done. Nothing notices data kept outside the database, so a new kind of file is deleted by name in `deletion.py`. A person can go while work for them is under way: a route's late write answers 409 (`late_writes.py`, which also declares it in the API's description for each `PUT` and `POST` of a signed-in person, unless the route is named there or declares a 409 of its own, which then says this one too), the interview's run ends as one that lost its claim, and a scoring batch ends as `person gone`, which is no failure. On the page a new signed-in panel goes in `Panels` in `frontend/src/components/Account.tsx`, which is off the page from the moment a deletion is asked for, since any request makes the person's row anew
- `uv run python -m job_board.scoring` rates up to 25 unscored open postings, and at most 100 in any 24 hours, for each person with a working key and a target title, on their own key, and exits: 0 finished, 1 a batch stopped on a failure or no key opened under this service key, 2 refused to start. It needs only `DATABASE_URL` and `MODEL_KEY_ENCRYPTION_KEY`, and refuses to start while any of `LANGSMITH_TRACING`, `LANGCHAIN_TRACING` or either with `_V2` is `true`, `1` or `yes`, or while `ANTHROPIC_CUSTOM_HEADERS` is set or `ANTHROPIC_LOG` is set to anything but empty; the tests run with all six unset
- `job_board/usage/` counts what the requests on a person's own key came to. Every request to a model on such a key is made inside `counted(...)` (`counting.py`), before anything reads its reply, and a new one goes there too: `tests/test_usage_counting.py` fails while a module that asks a model is not named there with the one that counts it. A new purpose is named in `purposes.py`, and in the table's check constraint, which needs a migration. A model is priced in `prices.py`, and again in `frontend/src/components/keyCosts.ts`, whose test fails while the two differ
- `src/job_board/functions/` holds two AWS Lambda handlers in one image: `dispatch.handler` queues one message for each person with a posting left to rate, before their search and title filters, `scoring.handler` runs one person's batch. They read `DATABASE_URL_PARAMETER`, `SCORING_QUEUE_URL` and `MODEL_KEY_ENCRYPTION_KEY_PARAMETER`, where a `..._PARAMETER` names an encrypted Systems Manager parameter, and refuse a database address that does not demand encryption, and the same six settings the scoring command refuses
- `docker buildx build --platform linux/arm64 --provenance=false -f functions.Dockerfile -t job-board-functions .` builds that image
- `uv run python -m job_board.evaluation` interviews three made-up people with the real interviewer, prints how right the saved profiles are and keeps the run in LangSmith; with `--without-langsmith` it prints the marks alone. It needs `DATABASE_URL`, `ANTHROPIC_API_KEY` and, with LangSmith, `LANGSMITH_API_KEY` (`LANGSMITH_ENDPOINT` is optional), costs up to 360 model calls, and exits: 0 finished whatever the marks, 1 an interview failed or LangSmith did not take every trace and mark, 2 refused to start. It makes and drops a database of its own on that server and reads no table of the one the URL names, which is why it alone may trace: keep it so. It refuses the same six settings scoring does, and turns tracing on in code
- `uv run python -m job_board.evaluation ratings [file]` rates postings a person has labeled and prints how far the ratings agree. It needs `ANTHROPIC_API_KEY` alone, opens no database, makes one call a posting for each of `--times`, at most 30 unless `--calls` allows more, and exits: 0 finished whatever the agreement, 1 a request failed, 2 refused to start. The file may be a real person's: it is refused inside any copy of this repository, and `evaluation/ratings/` turns tracing off around its calls and has no LangSmith path, so keep it so. What is sent comes from the service's own functions (`text_to_rate`, `profile_text`, `judged`, `rate`), never a copy of one, and `tests/test_ratings_as_the_service.py` fails when the two send different requests
- Before a batch asks the model, the checks in `CHECKS` (`job_board/scoring/selection.py`) drop postings by title alone; `tests/invented_titles.txt` holds 189 made-up titles with what each of five made-up people's rules should say, so a change to a word list, a language or how a title is read is measured there. The kinds of drop are named in four places: `DropKind`, the `dropped_postings` check constraint, which needs a migration, `frontend/src/components/FilteredList.tsx`, which says each as a sentence, and `DroppedPostings.tsx` beside it, which says what lets each back

Front end, from `frontend/` (Node 24.15 or newer on the 24 line, or 26 or newer):

- `npm ci` installs from the lock file
- `npm ci --prefix codegen` installs the type generator, again after each change to `codegen/package-lock.json`; `npm run api:types` then regenerates `src/api/schema.ts` from `backend/openapi.json`
- CI runs `npm ci`, regenerates the API types and fails if they differ from the committed file, then `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`, in that order
- `npm run dev` serves the app and passes `/api/…` to the backend on port 8000
- `VITE_CLERK_PUBLISHABLE_KEY` in `frontend/.env.local` turns sign-in on; the tests mock `@clerk/react`

Fetcher, from `fetcher/` (Go 1.27.3 or newer):

- `test -z "$(gofmt -l .)"`, `go vet ./...` and `go run honnef.co/go/tools/cmd/staticcheck@2026.2.2 ./...`
- `go test -race ./...` (needs the database and uv: each test package creates its own database, migrates it with `uv run --locked alembic upgrade head` in `backend/`, and drops it; the server is `DATABASE_URL`'s, or else `backend/.env.example`'s)
- `DATABASE_URL=… GREENHOUSE_BOARDS=<token>,<token> go run ./cmd/fetcher` reads those Greenhouse boards once into a migrated database; `LEVER_BOARDS` and `ASHBY_BOARDS` do the same for theirs, `JOBICY_GEO=usa,canada` reads Jobicy's feed for those places, and at least one of the four is needed. Tests never ask a source, they serve the invented answers in each source's `testdata/` under `internal/`
- Jobicy's feed lists only a week of jobs, so each source says which kind it is (`Lists` in `internal/sources/sources.go`), and a missing job of Jobicy's is closed only when Jobicy answers that it is closed, when it expires, or when Jobicy does not know it, last said it was open three days ago or more, and did not know it in an earlier finished run since (`WriteBoard` in `internal/store/store.go`; what has expired is also closed at the end of every run, by `CloseExpired` in `internal/store/expired.go`). Jobicy's terms: at most one start an hour, which the run keeps in `fetch_runs`, none at minute 00, which the schedule keeps, and its name and a link wherever one of its jobs is shown (`frontend/src/components/SourceCredit.tsx`)
- Every run then reads the boards that live rows of `pasted_links` name and the settings do not, at most 200, and closes the postings of a board only removed links name, or links that went with their person's data, which `left_boards` keeps (`internal/run/links.go`)
- The last part of a run reads the application forms that are due, of a source that has a reader of them (`internal/run/forms.go`). The line giving Greenhouse its reader in `internal/sources/sources.go` is the switch: without it no form is asked for, and nothing else changes but the test in `sources_test.go` that expects it. What counts as a written answer is said once, in `internal/form/form.go`, and a change to it comes with a revision that empties `posting_forms`, since a form is read again only when its job changes; which counts make a job quick to apply to is said once, by `PostingForm.quick_apply` in `backend/src/job_board/models.py`
- `GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -tags lambda.norpc -o bootstrap ./cmd/fetcher-lambda` builds the same run as an AWS Lambda function, which reads the database's address from the Systems Manager parameter `DATABASE_URL_PARAMETER` names
- The fetcher never creates or alters a table: a schema change is a backend Alembic revision
- A source is named in six places, and a new one is written in each that applies to it: the fetcher's list, with its setting (`internal/sources/sources.go` and `internal/settings/settings.go`), where one that publishes its application forms is given its reader of them too; `_LISTS_OTHERS_JOBS` in `backend/src/job_board/duplicates.py`, if it lists other employers' jobs; `frontend/src/components/SourceCredit.tsx`, if it asks to be credited; `Source` in `backend/src/job_board/links/addresses.py`, if a person can paste a link to it; the `source_is_known` check on `pasted_links`, which then needs a migration; and the deployment (`infra/app/variables.tf`, `infra/app/functions.tf` and `.github/workflows/deploy-aws.yml`). Tests compare the two lists of links with each other and with the fetcher's; nothing notices a source missing from `duplicates.py` or `SourceCredit.tsx`. For a source a person can paste a link to, the type check asks for the front end's two lists, and nothing asks for the sentences that name those sources (`frontend/src/components/LinksPanel.tsx`, `backend/src/job_board/links/routes.py` and `README.md`)

Container image, from the repository root (it serves the pages at `/` and the API under `/api`):

- `docker build --build-arg VITE_CLERK_PUBLISHABLE_KEY=<key> -t job-board .` builds it; without the argument the pages say sign-in is not configured
- `.dockerignore` lets in only the files it names, so a new file the build needs is added there
- `uvicorn job_board.pages:create_site --factory` is what it runs; it also needs `PAGES_DIRECTORY`, the folder of the front end's build, which the image sets. `job_board.app:create_app` still serves the API alone, at the root
- The image's command gives requests 30 seconds at shutdown and the interview's turns get 20 more; `maxShutdownDelaySeconds` in `render.yaml` must stay above the sum
- `uvx check-jsonschema==0.40.0 --schemafile https://render.com/schema/render.yaml.json render.yaml` checks the blueprint; CI runs it only when `render.yaml` or its own workflow changes
- `.github/workflows/main.yml` calls the backend, frontend and image workflows on every push to `main`; on other branches each runs by its own path filter. A new workflow whose failure must stop a deploy is added there
- The list of what the image is made of is in `.github/workflows/image.yml` and in `render.yaml`'s `buildFilter`: change both
- The base images in `Dockerfile` are pinned by digest, Python's twice; `docker buildx imagetools inspect <image>:<tag>` prints the current one

Infrastructure, from `infra/` (Terraform 1.17.3 or a later 1.17; no AWS account needed):

- `terraform fmt -check -recursive`
- For each of `bootstrap` and `app`: `terraform -chdir=<root> init -backend=false`, then `validate`, then `test`. The tests run against a mock provider and reach nothing
- `tflint --init`, then `tflint --recursive --config "$PWD/.tflint.hcl"`
- Never run `plan`, `apply` or `destroy` from a working session: only the owner applies `bootstrap`, and only the deploy workflow applies `app`
- Terraform never holds a secret: no file may create or read a Systems Manager parameter, and a test fails if one does
- A new kind of resource in `app` needs its permissions added to the deploy role in `bootstrap/deploy_role.tf`, and a function's new permission has to fit the boundary in the same file. The mock provider notices only the second
- The two roots repeat each other's names on purpose, and `app/tests/agreement.tftest.hcl` compares them

Public-content check, from the repository root:

- `python3 -m unittest discover -s tools/tests`
- `python3 tools/public_check.py --tracked`, `--history` and `--refs`

## Code conventions

- Typed throughout: mypy runs in strict mode over the source and the tests.
- Small modules, each with one job.
- A query that picks postings for a person to have rated or to be shown goes through `job_board.duplicates`, so a job listed on several boards is rated and shown once, if they write its company, title and place alike: one on Jobicy and on its employer's board is usually rated and shown twice, since Jobicy names a country where an employer names a city. The postings a person pasted are taken out first, by `left_to_rate`: they go ahead of the search and the checks, and are in no count or record of what those leave out. Code that drops postings in Python does so between `still_to_be_rated` and `one_board_each`, never after the choice.
- A change to a route rewrites `backend/openapi.json` and regenerates the front end's types in the same commit. Front end code and test fixtures use the generated types, never hand-written body shapes.
- Tests at every layer, written first; tests that need a database use the per-run database fixture, never a shared one.
- Test data uses `example.com` email addresses and `555-0100` to `555-0199` phone numbers.
- No test or tool reaches Clerk's or Anthropic's servers: backend tests sign tokens with a key they generate, answer the model key check through a fake, and score and interview with fake models, the real ones tested against a local server through `base_url`, and front end tests mock `@clerk/react` and `fetch`.
- No test reaches LangSmith: the evaluation's tests point the real client at a local server (`tests/canned_langsmith.py`).
- The evaluation's marking, report, data set and experiment modules know nothing of interviews, so another part can be measured with them.
- No test reaches a storage provider: the backend tests start a local S3 server (moto) once per run, and the service reads the store's address and credentials from its five settings alone, never `AWS_` variables or `~/.aws`.
- No private names, personal email addresses or phone numbers in any file, path, commit message or branch name: this repository is public, and the public-content check enforces it.
- Commit under the repository's configured identity; never pass `--author`.
- Comments explain the code and commit messages say what changed; neither refers to documents outside this repository.
