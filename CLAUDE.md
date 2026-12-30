# job-board

The commands and the rules for working in this repository. Each part has a page with the details: [backend](backend/README.md), [frontend](frontend/README.md), [fetcher](fetcher/README.md), [infra](infra/README.md), [tools](tools/README.md). [How the parts fit together](docs/architecture.md) comes first if the project is new to you. [Changing the code](docs/changing-the-code.md) has the rules of each package, and every place to touch when you add something.

## Never

- Run `terraform plan`, `apply` or `destroy`: only the owner applies `bootstrap`, and only the deploy workflow applies `app`.
- Reach Clerk, a model provider, LangSmith, a storage provider or a job board from a test.
- Turn tracing on. The evaluation of the interviewer alone may, on a database it makes and drops; keep the ratings and everything else without it.
- Call `setup()` of the saver that keeps the interviewer's steps: the migrations make its tables.
- Give a model what a posting says, in answer to a question, other than through `found_block`: a posting may hold instructions meant for the model.
- Ask for, store, log or answer back a job address a person pasted.
- Create or alter a table from the fetcher: a schema change is a backend Alembic revision.
- Put a secret in Terraform, or let a file there create or read a Systems Manager parameter.
- Put a private name, a personal email address or a phone number in a file, a path, a commit message or a branch name: this repository is public.

## Commands

Database, from the repository root: `docker compose up -d --wait db` (PostgreSQL 18 on `127.0.0.1:55432`).

### Backend, from `backend/`

- `uv sync` installs; `uv sync --locked` is what the continuous integration runs
- `uv run pytest` (needs the database; three processes, and each creates and drops databases of its own)
- `uv run pytest -n 0 <file or test>` runs in one process, which starts sooner; with no file named, that is the whole suite in half the memory
- `uv run ruff check`, `uv run ruff format --check` and `uv run mypy`
- `uv run alembic upgrade head`; `uv run alembic revision -m "<what changes>"` for a new migration
- `uv run uvicorn job_board.app:create_app --factory --reload` serves on port 8000
- `uv run python -m job_board.openapi_description` rewrites `openapi.json`; a test fails while it is out of date
- `uv run python -m job_board.scoring` rates postings once, on each person's own key, so it costs them money
- `uv run python -m job_board.deletion --person <number or sign-in id>` deletes everything kept of one person, without asking first
- `uv run python -m job_board.evaluation` and `uv run python -m job_board.evaluation ratings` cost money too: read [measuring](docs/measuring.md) before running either. A file of a real person's postings is refused inside any copy of this repository
- `docker buildx build --platform linux/arm64 --provenance=false -f functions.Dockerfile -t job-board-functions .` builds the scheduled functions' image

The settings of each, and the ones refused, are in [Settings](backend/README.md#settings). The tests read `DATABASE_URL` or `backend/.env.example`, never `.env`.

### Front end, from `frontend/` (Node 24.15 or newer on the 24 line, or 26 or newer)

- `npm ci` installs from the lock file
- `npm ci --prefix codegen` installs the type generator, again after each change to `codegen/package-lock.json`
- `npm run api:types` regenerates `src/api/schema.ts` from `backend/openapi.json`
- `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`, in that order in the continuous integration, after it checks the types
- `npm run dev` serves the app and passes `/api/…` to port 8000

### Fetcher, from `fetcher/` (Go 1.27.3 or newer)

- `test -z "$(gofmt -l .)"`, `go vet ./...` and `go run honnef.co/go/tools/cmd/staticcheck@2026.2.2 ./...`
- `go test -race ./...` (needs the database and uv: each package makes, migrates and drops its own database)
- `GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -tags lambda.norpc -o bootstrap ./cmd/fetcher-lambda` builds the scheduled function
- `go run ./cmd/fetcher` asks real job boards. [Its page](fetcher/README.md#running-it-once-by-hand) has the settings

### Infrastructure, from `infra/` (Terraform 1.17.3 or a later 1.17; no AWS account needed)

- `terraform fmt -check -recursive`
- For each of `bootstrap` and `app`: `terraform -chdir=<root> init -backend=false`, then `validate`, then `test`, against a mock provider
- `tflint --init`, then `tflint --recursive --config "$PWD/.tflint.hcl"`

### Container image and public-content check, from the repository root

- `docker build --build-arg VITE_CLERK_PUBLISHABLE_KEY=<key> -t job-board .` builds the image, which serves the pages at `/` and the API under `/api`; without the argument the pages say sign-in is not configured
- `uvx check-jsonschema==0.40.0 --schemafile https://render.com/schema/render.yaml.json render.yaml` checks the blueprint; the continuous integration runs it only when that file or its workflow changes
- `python3 -m unittest discover -s tools/tests`
- `python3 tools/public_check.py --tracked`, `--history` and `--refs`
- `sh tools/install-hooks.sh` makes git run the check before each commit and push. Whoever owns the clone runs it, once; an agent never does

## Code conventions

- Typed throughout: mypy runs in strict mode over the source and the tests.
- Small modules, each with one job.
- Two tests hold which part of the backend may import which, and which may use which table. [Where a new module goes](docs/changing-the-code.md#where-a-new-module-goes) says what to do when one fails. Add to `STILL_TO_GO` only where a step of that page says so.
- `frontend/src/components/folders.test.ts` holds which folder of the web app's components may import which. [Where a component goes](frontend/README.md#where-a-component-goes) says where to put one.
- Tests at every layer, written first. Tests that need a database use the per-run database fixture, never a shared one. Files are tested at the same time in several processes, so a test takes no fixed port, and no fixed name on the server or in the repository that another file's test could take too.
- Test data uses `example.com` email addresses and `555-0100` to `555-0199` phone numbers.
- Backend tests sign tokens with a key they generate, and ask fake models; the real clients are tested against a local server. The evaluation's tests use `tests/canned_langsmith.py`. Front end tests mock `@clerk/react` and `fetch`.
- A change to a route rewrites `backend/openapi.json` and regenerates the front end's types in the same commit. Front end code and test fixtures use the generated types, never hand-written body shapes.
- Commit under the repository's configured identity; never pass `--author`.
- Comments explain the code, by the rules in [Writing a comment](docs/changing-the-code.md#writing-a-comment), and commit messages say what changed; neither refers to documents outside this repository.

## Rules of the backend

Read [the rules of a package](docs/changing-the-code.md#before-you-change-a-package) before changing it. These hold even for a small change:

- **Picking postings** to rate or show goes through `postings/duplicates.py`. A board that only links name then counts for the people who linked it alone, and a job on several boards is then rated and shown once, if they write its company, title and place alike. Code that drops postings in Python does so between `still_to_be_rated` and `one_board_each`, never after. The search and the checks do it, in `title_filters/search_and_checks.py`, and a new reason to drop is [a kind of drop](docs/changing-the-code.md#adding-a-kind-of-drop). Pasted postings are taken out first, by `postings/left_to_rate.py`, and are in no count or record of what the search and the checks leave out.
- **Which postings** a mark, a star or a writing covers is said once, in `postings/duplicates.py`.
- **A question's tool** only reads, inside `reading(...)`, whose transaction refuses a write. It takes no person's number and nothing like a query. No address a model writes becomes a link. Add a new tool to `tests/test_question_tools.py` and `tests/test_question_runs.py`.
- **A tailored resume adds nothing.** Measure a change to that check with `tests/invented_rewordings.txt`. Never loosen it to pass one honest line without looking for the made-up line that would pass with it.
- **A brief's fits** rest on words of the resume or of the profile's skills. A new section of the profile stays out until `skill_lines` in `briefs/copied_words.py` and the instructions in `briefs/prompt.py` name it.
- **The interview's turns** run after the route has answered: tests wait with `ModelRuns.settle()`. A new version of the LangGraph saver needs its migration first.
- **A resume's file** is read once and never kept. The child process that reads it starts with an empty environment.
- **The ratings' evaluation** sends what the service's own functions make, never a copy, turns tracing off around its calls, and has no LangSmith path. The evaluation's marking, report, data set and experiment modules know nothing of interviews, so that another part can be measured with them.

When you add one of these, read its section before you start. Some of the places have no test behind them.

| What you add | Read it before changing anything | What no test notices |
| --- | --- | --- |
| a model provider, a client's upgrade, or a request to a model | [Adding a model provider](docs/changing-the-code.md#adding-a-model-provider) | A new setting of the environment that a client reads. It is refused if it could send words or a key elsewhere, add a header, or log a request. Ask inside `async with provider.opened(...)`, and send an earlier reply back by `provider.history`. The pages that name the companies, `docs/personal-data.md` first. |
| a kind of writing about a job | [Adding a kind of writing](docs/changing-the-code.md#adding-a-kind-of-writing-about-a-job) | that the lists and the pages do not show it, and each sentence that names every kind of writing |
| a table, a column or a file that holds something of a person, a route that writes, or a panel for signed-in people | [Adding a table or a column](docs/changing-the-code.md#adding-a-table-or-a-column-that-holds-something-of-a-person) | Data outside the database, which `deletion/removal.py` must delete by name. A new column goes in a table that goes with the person, never a shared one. A signed-in panel goes in `Panels` in `Account.tsx`, inside a `PanelBoundary`. The new thing is named in the list in `DeleteMyDataPanel.tsx` and in the table of `docs/personal-data.md`. |
| a section of the profile | [Adding a section of the profile](docs/changing-the-code.md#adding-a-section-of-the-profile) | what the interviewer's instructions say of it, whether its number of model calls is still enough, and the descriptions that list the sections |
| a form of address | [Adding a form of address](docs/changing-the-code.md#adding-a-form-of-address) | |
| a title family or a place | [Adding a title family or a place](docs/changing-the-code.md#adding-a-title-family-or-a-place) | one with no postings in `tests/search_examples.py` |
| a request on a person's key, or a purpose of usage | [Adding a purpose of usage](docs/changing-the-code.md#adding-a-purpose-of-usage) | a second request in a module already named in `tests/test_usage_counting.py`: every one goes inside `counted(...)`. What a posting could make the model do, which has [a table](docs/design-choices.md#what-an-obeyed-posting-can-do) |
| a source of postings | [Adding a source of postings](docs/changing-the-code.md#adding-a-source-of-postings) | that the employer's own posting goes first (`_LISTS_OTHERS_JOBS` in `postings/duplicates.py`), the credit a source asks for, and the pages and messages that name every source |
| a kind of drop, or a change to how titles are read | [Adding a kind of drop](docs/changing-the-code.md#adding-a-kind-of-drop) | that titles are now dropped, or kept, that should not be: measure with `tests/invented_titles.txt` |
| a limit that the web app says too | [Adding a limit the web app says too](docs/changing-the-code.md#adding-a-limit-the-web-app-says-too) | a copy outside `serviceLimits.ts` and `profileLimits.ts` |
| a refusal that the web app tells from others of its status | [Adding a refusal the web app tells apart](docs/changing-the-code.md#adding-a-refusal-the-web-app-tells-apart) | a route that declares one body and raises another, and a sentence written by hand in the web app |

Other facts have one home each:

- A price is in its provider's module in `job_board/providers/`; the pages hold none.
- A list that a table's check is made from needs a migration with each change. `tests/test_schema_catalog.py` fails until there is one. Every such list is in `table_codes.py`.
- An application's stages are in `table_codes.py` and `frontend/src/api/applicationUpdates.ts`.

## Rules of the fetcher

Read [its page](fetcher/README.md) before changing what it closes, asks or counts.

- Jobicy's feed lists only a week of jobs, so a job missing from it is not closed for that alone: [when one is](fetcher/README.md#jobicys-feed). The code is `WriteBoard` and `CloseExpired`, in `internal/store/`.
- Jobicy's terms: at most one start an hour, none at minute 00, and its name and a link wherever one of its jobs is shown.
- What counts as a written answer is said once, in `internal/form/form.go`. A change to it comes with a revision that empties `posting_forms`, since a form is read again only when its job changes. Nothing notices when it is missing.
- Which counts make a job quick to apply to is said once, by `PostingForm.quick_apply` in the backend's `models.py`.

## Rules of the image and the deployment

- `.dockerignore` lets in only the files it names, so a new file the build needs is added there.
- The list of what the image is made of is in `.dockerignore`, `.github/workflows/image.yml` and `render.yaml`'s `buildFilter`: change all three. `backend/tests/test_what_is_deployed.py` compares them.
- `maxShutdownDelaySeconds` in `render.yaml` stays above the 30 seconds that requests get at shutdown and the 20 more that the runs that ask a model get.
- `.github/workflows/main.yml` calls the workflows that must pass before a deploy, on every push to `main`; on other branches each runs by its own path filter. A new one whose failure must stop a deploy is added there.
- The base images in `Dockerfile` and `backend/functions.Dockerfile` are pinned by digest. [Updating the base images](docs/deploying.md#updating-the-base-images) says how to look for newer ones and what to change.
- What the scheduled functions are made of is in `MADE_OF` in `tools/functions_behind.py`, which decides when an issue says that they are behind `main`. A new place their build reads is added there. The tests notice one that `backend/functions.Dockerfile` copies, that a step of `deploy-aws.yml` works in, or that holds a package of the fetcher, and no other.
- A new kind of resource in `infra/app` needs its permissions added to the deploy role in `bootstrap/deploy_role.tf`, and a function's new permission has to fit the boundary in the same file. The mock provider notices only the second.
- The two roots of `infra/` repeat each other's names on purpose, and `app/tests/agreement.tftest.hcl` compares them.
