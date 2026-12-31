# The backend

This folder holds the service that the web app asks, in Python with FastAPI, and the commands that score postings and delete a person's data. This page is for whoever runs or changes them: their settings, their tests and what each package is for.

The backend also owns the database's tables, through its Alembic migrations, and builds the image of two scheduled functions. [How the parts fit together](../docs/architecture.md) shows where it stands among the others. Before you change the code, read [Changing the code](../docs/changing-the-code.md): the rules each package holds to, and every place to touch when you add something.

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

Settings come from the environment, or from `.env` in the folder a command runs in. `backend/.env.example` holds the settings of the service and of [the evaluation](../docs/measuring.md), with where to find each value: copy it to `.env`, which git ignores.

**The service needs these five.** It refuses to start without one, or with one that is malformed, and names it, never its value.

| Setting | What it is |
| --- | --- |
| `DATABASE_URL` | the database, as `postgresql://user:password@host:port/database`; `postgres://` works too |
| `CLERK_ISSUER` | the Frontend API URL of your [Clerk](https://clerk.com/) application, the service that signs people in |
| `CLERK_JWT_KEY` | that application's public key, in PEM form, which checks each sign-in without asking Clerk |
| `CLERK_AUTHORIZED_PARTIES` | the addresses of the pages whose sign-ins are accepted, separated by commas |
| `MODEL_KEY_ENCRYPTION_KEY` | 32 random bytes in URL-safe base64, which seal each person's model key in the database |

[The example file](.env.example) has the command that makes the last. Keep it safe and keep it fixed: if it is lost or changed, no saved key can be opened, and each person has to enter theirs again.

**`PAGES_DIRECTORY`** is the folder of the built web app. Leave it out in development, where `job_board.app` serves the API alone, at the root. The program that serves the pages at `/` and the API under `/api` needs it: `uvicorn job_board.pages:create_site --factory`. The container image runs that one and sets the folder.

If you start that program without the image, give uvicorn at least these two arguments from the last line of the `Dockerfile`. The comment above that line has the reason for each of the others.

- **`--workers 1`**, for a single process. Its memory holds how often each person had a model key checked, and whose turn it is to have a resume read, to preview a change to their [title filters](../docs/what-it-does.md#title-filters), or to search their [leads](../docs/glossary.md), the open jobs that the service lists for them. A second process would keep its own count and its own turns, and so let through as much again. uvicorn starts one by itself, unless `WEB_CONCURRENCY` in the environment asks for more.
- **`--http job_board.unread_answers:UnreadAnswerLimit`**, which ends a connection whose reader has stopped taking an answer while the service still holds part of it. uvicorn alone would keep the answer and the connection for as long as the reader liked.

Everything else you can run reads less, or settings of its own:

| What you run | What it reads |
| --- | --- |
| Alembic's migrations | `DATABASE_URL` alone |
| scoring, by hand | `DATABASE_URL` and `MODEL_KEY_ENCRYPTION_KEY` |
| [deleting a person's data](#deleting-a-persons-data-by-hand), by hand | `DATABASE_URL` alone |
| the scheduled functions | `SCORING_QUEUE_URL`, for the function that finds who has postings left to rate and puts a message for each of them in a queue. The other function takes the messages, and scores. `DATABASE_URL_PARAMETER` and `MODEL_KEY_ENCRYPTION_KEY_PARAMETER` name encrypted parameters in AWS that hold the values. They read no `.env`, and refuse a database address that does not demand encryption. |
| the evaluation of the interviewer and of the ratings | [its own settings](../docs/measuring.md) |
| the tests | `DATABASE_URL`, or else the one in `.env.example`; never `.env` |

## Settings the service refuses

The service sends people's words and keys to the model providers, through libraries that read settings of their own from the environment. A setting is refused if, whatever the code passes, it could send any of that somewhere else, add a key or a header to a request, or write a request to a log or a file. The service then does not start, whichever providers the saved keys are from. The log names each setting it refused, never the value.

| Setting | Refused | What it would do |
| --- | --- | --- |
| `LANGSMITH_TRACING`, `LANGCHAIN_TRACING`, and each with `_V2` | at `true`, `1` or `yes`, in capitals or not | send every request and reply to [LangSmith](https://www.langchain.com/langsmith), a service that keeps what a model was sent and what it answered |
| `LANGSMITH_GATEWAY` | at anything but `false`, `0`, `no` or empty | send requests, with the person's key, to LangSmith's gateway or another address |
| `ANTHROPIC_CUSTOM_HEADERS`, `OPENAI_CUSTOM_HEADERS` | even empty | add headers to each request |
| `ANTHROPIC_PROXY`, `OPENAI_PROXY` | unless empty | send each request, and the key, through a proxy |
| `ANTHROPIC_LOG`, `OPENAI_LOG`, `GOOGLE_GENAI_DEBUG` | unless empty | write what is sent to the log |
| `GOOGLE_GENAI_CLIENT_MODE` | unless empty | keep requests in files |
| `GOOGLE_GENAI_DEFAULT_HEADERS` | unless empty | add headers to each request |
| `GOOGLE_GENAI_HTTP_CLIENT` | unless empty | send by another client, whose failures the service does not know |
| `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_GENAI_USE_ENTERPRISE` | unless empty | ask another Google service, which does not take the kind of key that people save here |

The settings that programs of every kind read, such as `HTTPS_PROXY`, `ALL_PROXY` and `SSL_CERT_FILE`, are not refused. They are the choice of whoever runs the machine, and requests to the providers follow them. A proxy named there can read those requests, keys included, if the machine also trusts its certificates.

Scoring, the scheduled functions and the evaluation refuse the settings in the table above too. The evaluation refuses [a few more](../docs/measuring.md#what-langsmith-gets) for a run it keeps in LangSmith; they do nothing where tracing is refused. `src/job_board/environment_refusal.py` holds LangSmith's, and each provider's module in `src/job_board/providers/` its own. [Personal data](../docs/personal-data.md#what-is-sent-to-a-model) says what is sent, and to whom.

## Scoring by hand

Scoring is a command that a schedule can start. From `backend/`, with `.env` in place and the database migrated:

```sh
uv run python -m job_board.scoring
```

It rates postings for each person who has a working model key and at least one target title, on that person's own key, and exits. Each person gets at most 25 ratings a run, and 100 in any 24 hours, where a request that brought no rating counts as one if it may have been billed. They come in this order:

1. the postings that they asked for, by pasting a link or by adding the job with its text, whatever their title, place or title filters say;
2. the newest of the others that are inside [their search](../docs/what-it-does.md#searches) and pass [their title filters](../docs/what-it-does.md#title-filters).

It logs one line for each person, and says how many postings their search left out by title and by place. Those are counted in the log alone and recorded nowhere. With nobody ready, it prints nothing and exits 0.

The command rates a profile saved a moment ago. The schedule on AWS leaves a person out until their profile has gone half an hour without a change, but this command does not, even when a schedule of your own starts it.

A batch, below, is the postings that one run takes for one person.

| Code | When |
| --- | --- |
| 0 | every batch finished or had nothing to do. A batch has nothing to do when the person has no posting left, has reached the day's limit, or has another run at work for them; when their data was deleted, or their key removed or replaced, meanwhile; or when their key, though not everybody's, was sealed under another `MODEL_KEY_ENCRYPTION_KEY` |
| 1 | a batch stopped on a failure, such as a key its provider refused or a model it no longer finds; or no key at all opens under this `MODEL_KEY_ENCRYPTION_KEY` |
| 2 | it refused to start, on a setting that is missing, malformed or refused |

One posting's failure does not always stop a batch:

- **The provider refuses the request for one posting**, and not the key, its credit or a spending limit. The batch passes over that posting and logs it. A second such refusal, with no reply between the two, stops the batch.
- **A request gets no answer**, because it ran out of time or the provider failed, or it gets one that cannot be read. The posting is passed over in the same way if a later request of the batch is answered. A second such request stops the batch. So does a first one, if no later request of the batch is answered.
- **The connection fails.** The batch stops at once.
- **The key's account has reached a limit**, or Google refuses it for its billing. The batch stops at once, and the reason is kept beside the key, where its owner reads it. The next batch tries again, and its first reply clears the reason.
- **A reply is cut off**, mostly at the model's limit of length. It is logged, and the batch goes on.
- **A reply holds no rating**, one that was cut off included. The batch goes on, and that posting is not asked about again. If none of its first five replies holds one, the batch stops, since the fault is then with more than one posting. [When no reply holds a rating](../infra/README.md#when-no-reply-holds-a-rating) says what to do.

Each posting that was refused, or whose request got no answer, waits a day before it is asked about again, the one that stopped the batch too. So does one at which something failed in a way nobody foresaw. Otherwise two postings that a provider never takes would stop every later batch before it reached the others. A posting does not wait if the batch stopped at it because the connection failed, or because the key was refused or had reached a limit: the next batch may ask about it.

## Deleting a person's data by hand

This deletes everything the service keeps of one person, as their own **Delete my data** does. It is for whoever runs the service, when the person cannot press that themselves. [Removing somebody](../docs/deploying.md#removing-somebody) has the steps that come before it. From `backend/`:

```sh
SSL_CERT_FILE="$(uv run python -m certifi)" uv run python -m job_board.deletion --person 12
```

`SSL_CERT_FILE` says which certificates to trust for an encrypted connection, since Python's PostgreSQL library finds none by itself. A database on your own computer does not need it.

The command takes the number that this service's database gives the person, such as the 12 above, or the id that Clerk gives their account, which begins with `user_`. It takes nothing else, such as an email address, and does not repeat what it refuses. It asks nothing before it deletes, and deletes in the database that `DATABASE_URL` names.

| Code | When |
| --- | --- |
| 0 | the person was deleted, and the line it prints gives their number |
| 1 | nobody was deleted: no one here has that number or id, perhaps since they are deleted already; or something of theirs was still being saved, so run it again. Or it broke off with an error, and cannot say |
| 2 | it refused to start: it was not told whom, or `DATABASE_URL` is missing or malformed |

It breaks off with an error when the database does not answer or the connection is lost. If that was just as the deletion was written, the person is deleted and no line says so. Run it again: if it then says that nobody has that number or id, the person is deleted.

## Testing it

From `backend/`, with the database running:

```sh
uv run pytest
uv run ruff check
uv run ruff format --check
uv run mypy
```

The tests run in three processes at once, and all of one file's tests run in the same one. For one file or one test, ask for one process, which starts sooner and shows what a test prints:

```sh
uv run pytest -n 0 -s tests/web/test_health.py
```

When memory is short, `uv run pytest -n 0` runs every test in one process, which takes more than twice as long and half the memory. For more processes, say how many: `uv run pytest -n 6`.

Each process creates databases of its own and drops them at the end, on the server `DATABASE_URL` names. So two runs at once, from two copies of the repository, do not disturb each other. What a killed run leaves is dropped by the first run more than a day later. The tests never read `.env`, so a database you named there is never touched.

The tests need no account and no key, and reach no company's servers:

| In place of | The tests use |
| --- | --- |
| Clerk | session tokens signed with a key that each process generates |
| a model, for scoring, the interview and the rest | stand-in models with scripted answers |
| a model provider's servers | a small server on this machine, or a fake transport, which each provider's real client asks |
| AWS, for the scheduled functions | a local server, from the `moto` package, started once in each process |
| LangSmith | a local server, which the real client asks |

A guard holds them to that. `tests/only_this_computer.py` refuses a connection to any other computer, except the server `DATABASE_URL` names, and fails the test that tried one, even a test that expected a failure. A new test that fails this way needs a stand-in from the table. The file's opening says what the guard does not see.

Resume text is read in a child process with limits on its time and memory. macOS refuses the memory limit, so the tests of it run on Linux alone, in the continuous integration.

The [web app](../frontend/README.md), the [fetcher](../fetcher/README.md#testing-it), the [functions' infrastructure](../infra/README.md#working-on-these-files) and the [public-content check](../tools/README.md) have their commands on their own pages. A change to this page alone starts the backend's checks, and no deploy.

## The API description

`openapi.json` describes every route, with what it takes and answers. The web app's types are made from it, so a change to a route rewrites both, in one commit. From `backend/`:

```sh
uv run python -m job_board.openapi_description
cd ../frontend
npm run api:types
```

`npm run api:types` needs the generator of the types [installed](../frontend/README.md#commands), and installed again after each change to `frontend/codegen/package-lock.json`. A backend test fails while `openapi.json` is behind the routes, and the web app's workflow fails while the types are behind the file.

## The packages

Under `src/job_board/`, the larger parts are packages and the smaller ones are modules, such as `settings.py` and `models.py`, which holds the tables. Some parts are features and some are code that features share: [Inside the backend](../docs/architecture.md#inside-the-backend) says which may use which.

| Package | What it is for |
| --- | --- |
| `briefs` | writes a page about one job when a person asks |
| `deletion` | removes everything kept of one person, when they ask or when whoever runs the service does |
| `evaluation` | measures the interviewer on made-up people, and the ratings against labels a person gave |
| `functions` | the two scheduled functions: one queues who has postings left, one scores for one person |
| `interview` | the interviewer, which asks one question at a time and fills in the profile |
| `job_notes` | what a person keeps beside a job for themselves: a note with their own fit and the details that they looked up, and the documents that they brought |
| `job_search` | which titles and places a posting must have to be rated for a person. `leads` reads places with it too, to order a person's leads and to search them |
| `leads` | lists a person's leads, as they search and order them; works out each one's rank, with the weights they chose or the defaults; keeps the weights they chose, and which jobs they starred |
| `links` | reads a pasted job address, and says how each pasted job stands |
| `marks` | the jobs a person applied to or passed on, the dated updates on an application, and how one lead stands now, marked or starred |
| `model_key` | tries a person's model key, seals it, and never shows it again; keeps why it failed, or why scoring last stopped on it |
| `model_runs` | what everything a person asks a model for shares: one at a time, the day's limit, how a run goes on after its route has answered, and how it ends |
| `own_jobs` | the jobs that a person adds themselves: listing them, reading one, adding one, correcting it, closing it, and removing it with all that is on it |
| `postings` | which postings count for a person, which are one job listed on several boards, which are left to rate, which a rating, a mark, a star, a note, a document or a writing covers, what a job that a person added holds and how it stands in their list, and the text of any posting as a model reads it |
| `profiles` | what a person says of their work and of the job they want: what each section may hold, the one document that keeps them all, and its text as a model reads it |
| `provider_choice` | what a person is shown when they choose a model provider: whose keys they can save, about what each use of one would cost, and how many ratings, questions, briefs and tailored resumes a day may have |
| `providers` | everything the service knows of each model provider: client, model, prices, failures, refused settings |
| `questions` | answers a question about a person's leads, with tools that only read |
| `resumes` | reads one PDF as it is uploaded, and keeps its text and the person's check of it |
| `scoring` | chooses a batch from the postings left for a person, and has each rated from 1 to 5 |
| `tailoring` | cuts and orders a person's resume for one job, and adds no fact |
| `text` | plain text, whatever it is about: its characters, its words, a number beside its noun, the most that a text or a list of them may hold, and how it is put before a model |
| `title_filters` | puts postings to a person's search and title filters, in plain code, before a model is paid; keeps the words they ruled out, and what was dropped |
| `titles` | reads job titles: the words, the role, the level and the languages in one, and the several titles that a person may type as one |
| `usage` | counts what each person's key was used for, and says about what that cost |
| `web` | what the routes of several features share: who is signed in, the settings and a request's session of the database, the answers that several give alike, and every refusal that the web app tells apart by its sentence |
| `writings` | what is kept of anything a model writes about a job, such as a brief |
