# Getting started

This page takes you from a clone of the repository to a first scored lead, on your own computer. You can stop after the first part, which needs no account anywhere and shows the web app and the service running.

## What to install

The commands are for a Unix shell, such as those of macOS and Linux.

| Tool | Version | What needs it |
| --- | --- | --- |
| [Docker](https://docs.docker.com/get-docker/) | any with `docker compose` | the database, PostgreSQL 18 |
| [uv](https://docs.astral.sh/uv/) | a current one | the service and scoring; it installs Python 3.14 if you do not have it |
| [Node](https://nodejs.org/) | 24.15 or newer on the 24 line, or 26 or newer | the web app |
| `openssl` | the one your system has | the commands of step 2 below, which make two keys for the service's settings |
| [Go](https://go.dev/dl/) | 1.27.3 or newer | the fetcher, which reads the job boards, in [Your first scored lead](#your-first-scored-lead) |

## Look around without an account

The service refuses to start without settings for sign-in and for sealing model keys. The commands below make up the ones for sign-in, so nobody can sign in yet, and make a real key for the sealing.

**1. Start the database**, from the folder you keep projects in:

```sh
git clone https://github.com/philbenson/job-board.git
cd job-board
docker compose up -d --wait db
```

It ends by saying that the container is healthy. The database listens on `127.0.0.1:55432`, for this computer alone.

**2. Write the settings and start the service**, in the same terminal:

```sh
cd backend
cat > .env <<END
DATABASE_URL=postgresql://job_board:job_board@127.0.0.1:55432/job_board
CLERK_ISSUER=https://sign-in.example.com
CLERK_JWT_KEY="$(openssl genrsa 2048 | openssl rsa -pubout)"
CLERK_AUTHORIZED_PARTIES=http://localhost:5173
MODEL_KEY_ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
END
uv sync
uv run alembic upgrade head
uv run uvicorn job_board.app:create_app --factory --reload
```

`alembic upgrade head` makes the tables. The last command keeps running. It says `Application startup complete` once it is ready.

**3. Start the web app**, in a second terminal, from the repository's folder:

```sh
cd frontend
npm ci
npm run dev
```

**4. Look.** Four addresses show what runs:

| Address | What you see |
| --- | --- |
| `http://localhost:5173` | the web app, with "Service is up" and "Sign-in is not configured" |
| `http://127.0.0.1:8000/docs` | every route of the service, with what it takes and answers |
| `http://127.0.0.1:8000/health` | `{"status":"ok","database":"ok"}` |
| `http://127.0.0.1:8000/me` | `{"detail":"sign-in required"}`, with the code 401, since you carry no sign-in |

With the database stopped, `/health` answers 503 within two seconds and says that the database is unreachable. The web app says "Service is unavailable" within about a minute, or sooner if you reload its page or leave its tab and come back.

If you restarted the computer, first start the database from the repository root with `docker compose up -d --wait db`, since it does not start by itself. To start both programs again, run only the last line of steps 2 and 3: from `backend/`, `uv run uvicorn job_board.app:create_app --factory --reload`, and from `frontend/`, `npm run dev`. The whole block of step 2 would write `.env` anew, with another encryption key, and a model key you had saved would no longer open.

## Sign in

Sign-in is by [Clerk](https://clerk.com/), a service that keeps the accounts. A development application there is free. Make one, then open the API keys page of its dashboard, which holds all three values you need.

1. In `backend/.env`, replace the two values you made up:
   - `CLERK_ISSUER` is the Frontend API URL, such as `https://your-app.clerk.accounts.dev`.
   - `CLERK_JWT_KEY` is the JWT public key, in PEM form. Keep it in double quotes, on its lines as copied, or on one line with `\n` between them.
2. Leave `MODEL_KEY_ENCRYPTION_KEY` as it is: it was real from the start.
3. Make `frontend/.env.local` with one line, `VITE_CLERK_PUBLISHABLE_KEY=` and the publishable key. This key is public by design.
4. Stop the service and the web app with Ctrl-C, and start each again with the last line of its step, 2 or 3 [above](#look-around-without-an-account).
5. Open `http://localhost:5173`, and not `127.0.0.1`. Every sign-in names the address of the page it came from, and the service accepts only those in `CLERK_AUTHORIZED_PARTIES`.

Choose "Sign in" and make an account. The page says "Signed in" once the service has recognised you, and then shows a panel for each thing you can do, such as saving a model key or filling in your profile.

## Your first scored lead

**1. Save a model key.** Each person brings a key of their own, from Anthropic, OpenAI or Google, and pays for what it does. The model key panel opens with the choice between the three, the steps for getting each, and what it is likely to cost. The service tries the key before it saves it. Then the panel shows the key's last four characters and the day it was checked.

**2. Add a target title.** In your profile, under "Target titles", add a title that many jobs have, such as "Software engineer", and save. The panel says "Saved". Only postings whose titles come near one of yours are rated.

**3. Run the fetcher**, in a third terminal, from the repository's folder. It reads [Jobicy](https://jobicy.com/), which asks not to be read at minute 00 of an hour, so do not start it as the hour turns:

```sh
cd fetcher
DATABASE_URL=postgresql://job_board:job_board@127.0.0.1:55432/job_board \
JOBICY_GEO=usa,canada \
go run ./cmd/fetcher
```

It reads about a week of remote jobs in two countries, and prints a line like this one:

```text
time=2026-12-24T12:17:04.000-05:00 level=INFO msg="board fetched" source=jobicy board=jobicy outcome=succeeded seen=180 new=180 closed=0
```

A second run within the hour says `outcome=skipped reason=too-soon`, since Jobicy also asks to be read no more than once an hour. To read the boards of companies you choose, add `GREENHOUSE_BOARDS`, `LEVER_BOARDS` or `ASHBY_BOARDS`. [The fetcher's settings](../fetcher/README.md#settings) say where to find a board's name.

**4. Run scoring**, in the same terminal:

```sh
cd ../backend
uv run python -m job_board.scoring
```

It asks the model about at most 25 postings, on your key, and prints a line for each person:

```text
INFO:     job_board.scoring.batch: person 1: 25 rated, 0 unreadable, finished (postings outside their search: 96 by title, 0 by place)
```

If it prints nothing, nobody has both a working key and a target title yet. The web app says that rating may wait until your profile has gone half an hour without a change. Only the [schedule on AWS](../infra/README.md) waits: this command does not.

If it says `0 rated`, the words after the counts give the reason:

- **`finished`, with many `by title`.** Few postings come near your titles. Add a more common one and run it again.
- **`finished`, with many `by place`.** They are in other places. Add places to your profile, or remote work, and run it again.
- **`finished`, with few of either.** Every posting in your search has been rated, or a [title filter](what-it-does.md#title-filters) dropped it. Read the boards again later.
- **Anything else** names what stopped it, such as `daily limit reached`, or a key its company refused. [Scoring by hand](../backend/README.md#scoring-by-hand) lists what can.

**5. Read your leads.** Reload the page. Under "Your leads" are the postings that were rated, best first, each with its score and the reasons for it.

Nothing runs by itself on your computer: run the fetcher and scoring again when you want new leads. The database's container goes on until you run `docker compose stop` in the repository's folder, which keeps what it holds. [What the job board does](what-it-does.md) describes the other panels, and [Deploying](deploying.md) puts it on a server.

## If something is wrong

| What you see | Why, and what to do |
| --- | --- |
| The service stops after a long trace that ends in the names of settings | Those settings are missing or malformed, and the last lines say what each must be. Mend them in `backend/.env`. |
| It stops because of a setting you did not write | Your environment holds one that could send what people write elsewhere. Unset it: [this list](../backend/README.md#settings-the-service-refuses) gives them all. |
| "Service is unavailable" on the page, or `Connection refused` from a command | The database or the service is not running. From the repository root, run `docker compose up -d --wait db` again, and look at the service's terminal. |
| "The service did not accept your sign-in" | You opened `127.0.0.1` in place of `localhost`, or the two Clerk values in `backend/.env` are not of the application whose publishable key is in `frontend/.env.local`. |
| "Your saved key ending in … can no longer be used", or scoring says `no key opens` | `MODEL_KEY_ENCRYPTION_KEY` was changed after the key was saved. Put the old value back, or enter the key again. |
