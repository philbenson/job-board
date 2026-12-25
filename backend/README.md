# The backend

This folder holds the service that the web app asks, in Python with FastAPI, and the command that scores postings. This page is for whoever runs or changes them: their settings, their tests, what each package is for, and what a change has to touch.

The backend also owns the database's tables, through its Alembic migrations, and builds the image of two scheduled functions. [How the parts fit together](../docs/architecture.md) shows where it stands among the others. Before you change the code, read [the rules of its package](#before-you-change-a-package), and the section below on what you are adding.

To start it, with `backend/.env` filled in as [getting started](../docs/getting-started.md) shows:

```sh
docker compose up -d --wait db
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn job_board.app:create_app --factory --reload
```

It serves on port 8000, and describes every route at `http://127.0.0.1:8000/docs`.

## Settings

Settings come from the environment, or from `.env` in the folder a command runs in. `backend/.env.example` holds those of the service and of the evaluation, with where to find each value: copy it to `.env`, which git ignores.

**The service needs these five.** It refuses to start without one, or with one that is malformed, and names it, never its value.

| Setting | What it is |
| --- | --- |
| `DATABASE_URL` | the database, as `postgresql://user:password@host:port/database`; `postgres://` works too |
| `CLERK_ISSUER` | the Frontend API URL of your [Clerk](https://clerk.com/) application, the service that signs people in |
| `CLERK_JWT_KEY` | that application's public key, in PEM form, which checks each sign-in without asking Clerk |
| `CLERK_AUTHORIZED_PARTIES` | the addresses of the pages whose sign-ins are accepted, separated by commas |
| `MODEL_KEY_ENCRYPTION_KEY` | 32 random bytes in URL-safe base64, which seal each person's model key in the database |

[The example file](.env.example) has the command that makes the last. Keep it safe and keep it fixed: if it is lost or changed, no saved key can be opened, and each person has to enter theirs again.

**Resume upload needs another five**, for a bucket in a store that speaks Amazon S3's protocol. Give all five or none.

| Setting | What it is |
| --- | --- |
| `S3_ENDPOINT_URL` | the store's `https` address, with no path: `https://<account id>.r2.cloudflarestorage.com` for Cloudflare R2, `https://s3.<region>.amazonaws.com` for Amazon S3. `http` is taken only for this machine, for a local stand-in. |
| `S3_REGION` | `auto` for R2, the bucket's region for S3 |
| `S3_BUCKET` | the bucket's name |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | a key allowed to write and delete objects in that bucket |

- With none of them, the service starts and logs once that resume storage is not set up. The resume routes answer 503, and the resume panel says so.
- With some but not all, it refuses to start and names the ones missing.
- It never reads an `AWS_` variable or `~/.aws`, so settings made for another project cannot send resumes elsewhere.

**`PAGES_DIRECTORY`** is the folder of the built web app, for the program that serves the pages at `/` and the API under `/api`: `uvicorn job_board.pages:create_site --factory`. The container image runs that one and sets the folder. Leave it out in development, where `job_board.app` serves the API alone, at the root.

Everything else you can run reads less, or settings of its own:

| What you run | What it reads |
| --- | --- |
| Alembic's migrations | `DATABASE_URL` alone |
| scoring, by hand | `DATABASE_URL` and `MODEL_KEY_ENCRYPTION_KEY` |
| the scheduled functions | `SCORING_QUEUE_URL`, for the one that fills the queue. `DATABASE_URL_PARAMETER` and `MODEL_KEY_ENCRYPTION_KEY_PARAMETER` name encrypted parameters in AWS that hold the values. They read no `.env`, and refuse a database address that does not demand encryption. |
| the evaluation of the interviewer and of the ratings | [its own settings](../docs/measuring.md) |
| the tests | `DATABASE_URL`, or else the one in `.env.example`; never `.env` |

## Settings the service refuses

The service sends people's words and keys to the model providers, through libraries that read settings of their own from the environment. A setting is refused if, whatever the code passes, it could send any of that somewhere else, add a key or a header to a request, or write a request to a log or a file. The service then does not start, whichever providers the saved keys are from. The log names each setting it refused, never the value.

| Setting | Refused | What it would do |
| --- | --- | --- |
| `LANGSMITH_TRACING`, `LANGCHAIN_TRACING`, and each with `_V2` | at `true`, `1` or `yes`, in capitals or not | send every request and reply to LangSmith |
| `LANGSMITH_GATEWAY` | at anything but `false`, `0`, `no` or empty | send requests, with the person's key, to LangSmith's gateway or another address |
| `ANTHROPIC_CUSTOM_HEADERS`, `OPENAI_CUSTOM_HEADERS` | even empty | add headers to each request |
| `OPENAI_PROXY` | unless empty | send each request, and the key, through a proxy |
| `ANTHROPIC_LOG`, `OPENAI_LOG`, `GOOGLE_GENAI_DEBUG` | unless empty | write what is sent to the log |
| `GOOGLE_GENAI_CLIENT_MODE` | unless empty | keep requests in files |
| `GOOGLE_GENAI_DEFAULT_HEADERS` | unless empty | add headers to each request |
| `GOOGLE_GENAI_HTTP_CLIENT` | unless empty | send by another client, whose failures the service does not know |
| `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE` | unless empty | ask another Google service, which takes no such key |

Scoring, the scheduled functions and the evaluation refuse the same ones. `job_board/environment_refusal.py` holds LangSmith's, and each provider's module in `job_board/providers/` its own. [Personal data](../docs/personal-data.md#what-is-sent-to-a-model) says what is sent, and to whom.

## Scoring by hand

Scoring is a command that a schedule can start. From `backend/`, with `.env` in place and the database migrated:

```sh
uv run python -m job_board.scoring
```

It rates postings for each person who has a working model key and at least one target title, on that person's own key, and exits. Each person gets at most 25 ratings a run, and 100 in any 24 hours, in this order:

1. the postings whose links they pasted, whatever their title, place or title filters say;
2. the newest of the others that are inside [their search](../docs/what-it-does.md#searches) and pass [their title filters](../docs/what-it-does.md#title-filters).

It logs one line for each person, and says how many postings their search left out by title and by place. Those are counted in the log alone and recorded nowhere. With nobody ready, it prints nothing and exits 0.

| Code | When |
| --- | --- |
| 0 | every batch finished or had nothing to do: no posting left, the day's limit reached, another run at work for that person, their data deleted meanwhile, or that one key sealed under another `MODEL_KEY_ENCRYPTION_KEY` |
| 1 | a batch stopped on a failure, such as a key its provider refused or a model it no longer finds; or no key at all opens under this `MODEL_KEY_ENCRYPTION_KEY` |
| 2 | it refused to start, on a setting that is missing, malformed or refused |

One posting's failure does not always stop a batch:

- **The provider refuses the request for one posting**, and not the key, its credit or a spending limit. The batch passes over that posting, records nothing of it, and logs it. A second such refusal stops the batch.
- **A request gets no answer**, because it ran out of time or the provider failed. The posting is passed over in the same way if a later request of the batch is answered. A second such request, or no answer after the first, stops the batch.
- **The connection fails.** The batch stops at once.
- **A reply is cut off** at the model's limit of length. It is logged, and the batch goes on.

## Testing it

From `backend/`, with the database running:

```sh
uv run pytest
uv run ruff check
uv run ruff format --check
uv run mypy
```

Each run of the tests creates a database of its own and drops it at the end, on the server `DATABASE_URL` names. They never read `.env`, so a database you named there is never touched.

The tests need no account and no key, and reach no company's servers:

| In place of | The tests use |
| --- | --- |
| Clerk | session tokens signed with a key that each run generates |
| a model, for scoring, the interview and the rest | stand-in models with scripted answers |
| a model provider's servers | a small server on this machine, or a fake transport, which each provider's real client asks |
| the resume store | a local S3 server, from the `moto` package, started once a run |
| LangSmith | a local server, which the real client asks |

Resume text is read in a child process with limits on its time and memory. macOS refuses the memory limit, so the tests of it run on Linux alone, in the continuous integration.

The [web app](../frontend/README.md), the [fetcher](../fetcher/README.md#testing-it), the [functions' infrastructure](../infra/README.md#working-on-these-files) and the [public-content check](../tools/README.md) have their commands on their own pages. A change to this page alone starts the backend's checks, and no deploy.

## The API description

`openapi.json` describes every route, with what it takes and answers. The web app's types are made from it, so a change to a route rewrites both, in one commit. From `backend/`:

```sh
uv run python -m job_board.openapi_description
cd ../frontend
npm run api:types
```

The second needs its generator, [installed once](../frontend/README.md#commands). A backend test fails while `openapi.json` is behind the routes, and the web app's workflow fails while the types are behind the file.

## The packages

Under `src/job_board/`, each larger feature has a package. The modules beside them are what several share, such as `settings.py`, `models.py` for the tables, and `duplicates.py` for a job listed on several boards.

| Package | What it is for |
| --- | --- |
| `briefs` | writes a page about one job when a person asks |
| `evaluation` | measures the interviewer on made-up people, and the ratings against labels a person gave |
| `functions` | the two scheduled functions: one queues who has postings left, one scores for one person |
| `interview` | the interviewer, which asks one question at a time and fills in the profile |
| `links` | reads a pasted job address, and says how each pasted job stands |
| `marks` | the jobs a person applied to or passed on, and the dated updates on an application |
| `model_key` | tries a person's model key, seals it, and never shows it again |
| `on_request` | what everything a person asks a model for shares: one at a time, the day's limit, how a run ends |
| `providers` | everything the service knows of each model provider: client, model, prices, failures, refused settings |
| `questions` | answers a question about a person's leads, with tools that only read |
| `resumes` | keeps one PDF in the bucket and its text in the database |
| `scoring` | chooses postings and has them rated from 1 to 5 |
| `searches` | which titles and places a posting must have to be rated for a person |
| `tailoring` | cuts and orders a person's resume for one job, and adds no fact |
| `title_filters` | drops postings by title, in plain code, before a model is paid |
| `usage` | counts what each person's key was used for, and estimates what it will cost |

## Before you change a package

Each package holds to a few rules, and some have no test behind them.

**`questions`.** A posting may hold instructions meant for the model. So a tool only reads, inside `reading(...)`, and takes neither a person's number nor anything like a query. It gives what it finds through `found_block`. A new tool is added to the test of its fields in `tests/test_question_tools.py`, and to the test of a model that obeys a posting in `tests/test_question_runs.py`. No address a model writes becomes a link: an answer names a lead by its number, and only one that a tool of that run gave. A question gets at most six model calls.

**`briefs`.** One request, with no tools. Each fit rests on words of the resume, or of the skills in the profile, and `copied_words.py` looks for them there. Its `skill_lines` names the sections let in, so a new section of the profile stays out until it is added there and in the instructions in `prompt.py`.

**`tailoring`.** It may add nothing. `added_facts.py` holds each line the model writes to the lines it says it came from, and refuses when in doubt. `tailored.py` then puts the person's own words in its place and counts it. To change that check, first add lines to `tests/invented_rewordings.txt`, those it should refuse as well as those it should let stand. Never loosen it to pass one honest line without looking for the made-up line that would pass with it.

**`interview`.** A turn runs as a task of the service, after the route has answered: tests wait for it with `ModelRuns.settle()` and script the model with `tests/scripted_model.py`. The interviewer's steps are kept in the tables of LangGraph's PostgreSQL saver, the library's own store. The migrations make those tables, and the service never calls the saver's `setup()`. `tests/test_checkpoint_tables.py` fails when an upgrade would build them differently, so a new version of the saver needs its migration first.

**`marks`.** The interviewer is told the latest jobs passed on with a reason (`passes.py`), as data between `<passed>` tags. The stages of an application are named in `updates.py`, in the table's check constraint, which needs a migration, and in `frontend/src/api/applicationUpdates.ts`.

**`resumes`.** The text is read by `python -I -m job_board.resumes.text_child`, which the service starts with an empty environment and limits on processor time and memory.

**`duplicates.py`.** It says once which postings a mark, a star or a writing covers (`marks_of_job`, `stars_of_job`, `writings_of_job`). `lead_search.py` puts starred leads first in each order, and marking a job leaves its star, so an undone mark brings the lead back starred. A query that picks postings to rate or show goes through this module. One dropped in Python is dropped between `still_to_be_rated` and `one_board_each`: later than that, it would hold back its copies on other boards.

**`evaluation`.** It makes and drops a database of its own and reads no table of yours, which is why it alone may turn tracing on. The ratings may be measured on a real person's file, so that part turns tracing off around its calls. What it sends comes from the service's own functions, never a copy, and `tests/test_ratings_as_the_service.py` holds the two alike.

## Adding a model provider

A person's provider is read from their key's own row, never from a constant. The rest of the service holds a `Provider` and asks it, so a new one is written in these places:

1. **Its module**, `providers/<name>.py`: client, address, model, prices, failures and refused settings. Import its library inside the functions that need it, never at the top, since every process imports every module and pays for it in memory. What cannot be written without the library goes in a second module, as `anthropic_chat.py` does.
2. **Its name**: a line in `providers/named.py`, its code in `ProviderCode` in `providers/provider.py`, and the `provider_is_known` check on `model_keys` in `models.py`, with a migration. `tests/test_providers.py` compares the three.
3. **Its library's name** in `CLIENTS` in `tests/test_provider_seam.py`, which fails until it is there. The same file fails when a module outside `providers/` imports a provider's library, or one provider's own module, which only `evaluation/settings.py` may.
4. **Its canned answers**: a module like `tests/canned_openai.py`, named in `tests/canned_providers.py`. That puts it through every test the others pass.
5. **Its requests on record**, in `tests/what_<code>_is_sent.json`. `WRITE_WHAT_IS_SENT=1 uv run pytest tests/test_what_a_provider_is_sent.py` writes the file, to be read in the diff.
6. **A failure no other provider has**, if there is one: in `interview/failures.py`, in each table's check that lists them, with a migration, and in the pages' sentences, which the type check asks for.
7. **The web app**: its code in `frontend/src/api/modelProviders.ts`, and its steps for getting a key in a file beside `KeySetup.tsx`. The type check asks for both. Its name, addresses and costs come from the service.

These rules hold for every provider:

- Ask for a model inside `async with provider.opened(...)`, or have whoever opened it close it, since not every client closes its connections.
- A reply that goes back to the model later is marked with its key by `noted` and sent by `provider.history`. Another provider or key may have written it, and it may hold a tool call that was never answered, which OpenAI refuses.
- A change to anything sent to a provider fails `tests/test_what_a_provider_is_sent.py`. If you meant it, write the file again as in step 5.
- Read each upgrade of a client for new settings of the environment, by [the rule above](#settings-the-service-refuses). Its tests hold the ones it reads today to change nothing, and nothing notices a new one.

## Adding a kind of writing about a job

A brief is one kind, a tailored resume the other.

1. **Its name** in `WritingKind` in `writing_kinds.py`. The table's check is made from it, so it needs a migration, and the test that compares the tables with the migrations fails until there is one.
2. **Its package**, with a `Writing` that holds its limits, as `briefs/asking.py` does, its run, and its routes, included in `app.py`.
3. **Its `listed.py`**, which `leads.py` and `marks/reading.py` ask whether a job has one.
4. **[Its purpose of usage](#adding-a-purpose-of-usage).**
5. **The web app**: its requests in `frontend/src/api/`, and its panel in `LeadWritings.tsx`.

Nothing notices when the third or the fifth is missing.

## Adding a table or a column that holds something of a person

`DELETE /me` deletes the resume's file, then the person's row, and every other row of theirs goes with it. So a new one has to hang on that row.

1. **The table** references `people`, or a table that does, with `ON DELETE CASCADE`. A new column goes in such a table, never in a shared one.
2. **A row for it** in `PLANTS` in `tests/test_deletion_reach.py`. A table or column that says nothing of anyone is named in `SHARED` there instead. The tests fail until one or the other is done.
3. **A new kind of file** is deleted by name in `deletion.py`. Nothing notices data kept outside the database.
4. **A new route that writes** can find the person gone, and answers 409. `late_writes.py` adds that to the description of each `PUT` and `POST` of a signed-in person. A route that saves nothing new is named there, and one with a 409 of its own says this reason too.
5. **A new panel for signed-in people** goes in `Panels` in `frontend/src/components/Account.tsx`, which leaves the page as soon as a deletion is asked for. Any later request would make the person's row anew.

Work under way when a person goes ends quietly. The interview's run ends as one that lost its claim, and a scoring batch as `person gone`, which is no failure.

## Adding a source of postings

| Where | What | If you forget |
| --- | --- | --- |
| `fetcher/internal/sources/sources.go` and `internal/settings/settings.go` | the source and its setting, whether its feed lists every open job or only the newest (`Lists`), and its reader of application forms if it publishes them | it is never read |
| `_LISTS_OTHERS_JOBS` in `duplicates.py`, if it lists other employers' jobs | that the employer's own posting goes first | nothing notices |
| `frontend/src/components/SourceCredit.tsx`, if it asks to be credited | its name and link beside each job | nothing notices |
| `infra/app/variables.tf`, `infra/app/functions.tf` and `.github/workflows/deploy-aws.yml` | its setting, for the scheduled fetcher | the deployed fetcher never reads it |

If a person can paste a link to it, there is more:

| Where | What | If you forget |
| --- | --- | --- |
| `Source` in `links/addresses.py` | its name, and [its form of address](#adding-a-form-of-address) | its links are refused |
| `source_is_known` on `pasted_links` in `models.py`, with a migration | its name | a test compares it with `Source`, and another with the fetcher's list |
| `frontend/src/api/links.ts` and `LinksPanel.tsx` | its name, in two lists | the type check fails |
| `LinksPanel.tsx`, `links/routes.py`, [what the job board does](../docs/what-it-does.md) and the [front page](../README.md) | the sentences that name such sources | nothing notices |

## Adding a form of address

Add a `_Form` in `links/addresses.py`, and the addresses it takes and refuses in `tests/test_link_addresses.py`. The address itself is never requested, stored, logged or answered back: only the source, the board and the posting it names are kept.

## Adding a title family or a place

Title families, the titles that count as near one another, are in `searches/title_families.py`. Places are in `searches/place_names.py`. For either, add postings to `tests/search_examples.py` that the search should keep, and some it should leave out. The search and the order of the leads both read places and companies through `searches/places.py`, and the tables `CITIES` and `COMPANIES` in that test file hold the two to one reading.

## Adding a purpose of usage

1. **Its name** in `Purpose` in `usage/purposes.py`, with a migration, since the table's check is made from it.
2. **The request** goes inside `counted(...)`, before anything reads its reply.
3. **The module that asks**, in `COUNTED_BY` in `tests/test_usage_counting.py`, with the one that counts it. The test fails until it is there, but it looks at whole files. A second, uncounted request in a module already named passes it.
4. **The web app's words for it**, in `frontend/src/api/usage.ts` and `UsagePanel.tsx`. The type check asks for them.

A model is priced once, in its provider's module. What a key is likely to cost is worked out in `usage/estimates.py`, from the service's own limits and texts, and replies of an assumed length. The pages read that from `GET /model-providers`, and hold no price.

## Adding a kind of drop

The checks that drop postings by title are listed in `CHECKS` in `scoring/selection.py`. Measure a change to a word list, a language or the reading of a title with `tests/invented_titles.txt`: 189 made-up titles, each with what the rules of five made-up people should say. A new kind of drop is named in these places:

1. `DropKind` in `title_filters/checks.py`;
2. the check on `dropped_postings` in `models.py`, with a migration. No test compares the two lists;
3. `frontend/src/api/filters.ts`, and the sentences of `FilteredList.tsx`, which says why, and of `DroppedPostings.tsx`, which says what lets it back. The type check asks for all three.
