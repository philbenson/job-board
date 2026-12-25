# job-board

A job board that reads postings for you. You describe the work you want; every day it fetches new postings and scores each one against your profile, using your own model key, so the best matches come first.

## Where it stands

It is early. What exists today is the skeleton of the backend and the web app, sign-in, the model key, the profile, saved through the service, the posting fetcher, scoring, what a key was used for and about what that cost, resume upload, with the resume's text read and checked, the leads list, the title filters, links to jobs a person pastes, marking a lead as applied to or passed on, dated updates on an application, stars on leads, a tag on those that are quick to apply to, the onboarding interview, questions about a person's own leads, answered by a model, a brief about one job, written by a model when it is asked for, a person's resume tailored for one job, and deleting everything kept of a person:

- a FastAPI service with `GET /health`, which reports whether the database answers, `GET /me`, which answers the signed-in person's id, `DELETE /me`, which deletes everything kept of them, `/model-key`, where the signed-in person reads, saves and removes their own API key from Anthropic, OpenAI or Google, `GET /model-providers`, which answers the three they can choose from, each with its pages and about what its model costs, `GET /usage`, which answers what that key was used for in the last 30 days and about what it cost, `GET /profile`, which reads the signed-in person's profile, with a `PUT` route under `/profile/` for each of its sections, `POST /leads/search`, which answers the open postings scored for the signed-in person, without those of jobs they have marked, 100 at a time with a count of all, those of one place, company, kind of workplace or age when asked, the starred ones first and then highest rank, newest or highest pay first, each company's together when asked, each with whether it is quick to apply to, a job found on several boards once (but usually twice when it is on Jobicy and on its employer's board, since Jobicy names a country where an employer names a city), `/marks`, where the signed-in person marks a lead as applied to or passed on, reads each kind back and undoes a mark, with `/marks/{posting_id}/updates`, where they add, correct and remove dated updates on one they applied to, `/stars`, where the signed-in person stars a lead or takes its star away, `GET /leads/{posting_id}/standing`, which answers whether one lead is marked or starred now, `/lead-weights`, where the signed-in person reads and saves how much each part of that rank counts, `/filters/words`, where the signed-in person reads and replaces the words they rule out of a job title and `/filters/words/preview` says what a change would drop and let back before it is saved, `GET /filters/dropped`, which answers the open postings dropped for them, newest first, the newest 100 with a count of all, a job dropped on several boards once (with the same exception), `/links`, where the signed-in person adds a job by pasting its address, reads how each one stands and removes it, and `/interview`, where the signed-in person starts, answers, retries, reads and removes their onboarding interview;
- sign-in through Clerk: the web app signs a person in, and the service checks their session token on every request that needs a person and keeps one row per person, added on their first request;
- the profile, in ten sections, each replaced whole through its own route: the job titles they are looking for; nearby titles and whether a role one level down is fine; where they will work; pay; skills and years of each; requirements they lack but would apply without, and what they would give up; deal-breakers among industries, company sizes and recruiting agencies; companies to watch and jobs already applied to; how many leads a day they would like, and from what score a brief, which are both kept and not used yet: every lead is listed, and a brief is written when they ask for one; and rules of their own. Every section but the titles reads as null until its first save, each has its own limits, and saving one leaves the rest as they were. Pay is annual base pay in whole US dollars, and places are US states, by postal code, and city names as the person typed them;
- the model key: a person chooses whose model does all of their work, Anthropic's, OpenAI's or Google's, and saves one API key of their own from that company. The service checks the key with that company before saving it, keeps it sealed so only the service can open it, and from then on shows only its last four characters. There is one key to a person: saving another, of the same company or not, replaces it, and everything they had carries on with the new one. The panel says about what each choice costs, and for the one chosen how to get a key, step by step, and how to limit the spending. How well each model judges a posting has not been compared;
- usage: for each reply that a person's key paid for, whether to rate a posting, to interview them, to answer a question about their leads, to write a brief about one or to tailor their resume for one, the service adds to that day's counts of requests and of tokens, and keeps nothing of what was asked or said. `GET /usage` answers the last 30 days of them, with about what they cost: an estimate from the published prices of each company whose key was used, with the date those were read, and not what the person is billed. Whatever else uses the key is not counted, nor is a request whose reply never came. It limits nothing;
- the resume: `/resume`, where the signed-in person uploads one PDF of up to 5 MB, replacing any before it, reads its size and when it was uploaded, and removes it; the service keeps the file in an S3-compatible bucket, such as Cloudflare R2 or Amazon S3, with a row describing it in PostgreSQL. At upload the service reads the file's text, up to 15,000 characters, and keeps it beside that row; `/resume/text` reads it back and saves the person's checked copy, corrected or typed in where nothing could be read, and refuses a save once a newer file has replaced the one the text came from. The web app has a panel for all of it;
- scoring: a command that rates each open posting from 1 to 5 against the person's profile, with a one-line reason, a fit out of 100, up to five matches and five gaps, what to ask for within the posted pay, and the pay, workplace and office days the posting states, for each person with a working key and at least one target title, on that person's own key, up to 25 new postings per person each run and at most 100 in any 24 hours, rating a job found on several boards once (but usually twice when it is on Jobicy and on its employer's board, since Jobicy names a country where an employer names a city), and exits; when the model's provider refuses a key, it stops using that key and the model key panel tells the person why, until they save a new one;
- searches: of everything the boards list, only the postings a person's titles and places reach are scored; a target or nearby title finds its other spellings and levels, and the other titles employers use for client services, operations coordination, implementation and software engineering work;
- title filters, which drop a posting before any model reads it: when the part of its title naming the role holds a word or phrase the person ruled out, unless that part also holds one of their target or nearby titles; when the title names an internship or other training and none of their target or nearby titles does; when it names a junior, entry-level or new graduate job, and not one open to a higher level too, and they have said which titles they would consider without saying that a lower level is fine or naming such a level themselves; or, once their skills name a programming language, when it names some and none of them is theirs, though a title that names any one of their skills is kept. Only postings inside the person's search are checked. Every posting dropped is kept with the word that dropped it, and is let back once nothing drops it;
- links: a person pastes the address of a job on Greenhouse, Lever or Ashby, and the service keeps which source, board and posting it names, never the address, and never asks for it. The next run of the fetcher reads that job's board, and the person's next run of scoring with room under their daily limit rates the job before any other, whatever their titles, places and filters say, unless they have marked it, on the board they named; its copies on other boards then read that rating. Each link says whether its board has been read yet, whether the job is open, closed or not listed there, and, once it is scored, its score, its fit and the reason, read from its own rating or from its copy's on another board. A person can have 25 links at once and add 50 in 24 hours. A job whose link is removed keeps its score, but leaves the person's leads if nothing else reads its board. An employer's own page is refused, and so are a job on Lever's European site, whose boards the fetcher cannot read, and one on a board whose name the service cannot read yet;
- marks: a person says they applied to a lead, or passes on it with or without a reason, and the job leaves their leads at once and is not scored for them again, on that board or on another that writes its company, title and place alike. What they marked is kept with its lead as it stood, so the list still reads when the posting closes, and undoing a mark makes an open job a lead again. A job they applied to also keeps what has happened since, at most 50 updates, each with its day, its stage and a note if they write one; undoing the mark removes them, so the service refuses an undo that would remove more than the person was told of. A reason for passing changes no score: the interviewer reads it;
- stars: a person stars a lead to have it above the others in every order, and under its company when the leads are grouped, until they take the star away or mark the job. What is searched for still applies to a starred lead, and a star changes no score. It counts for the job, as a mark does, so it stays when the lead shown is another board's copy; marking a job leaves the star in place, so undoing the mark brings the lead back starred;
- the onboarding interview: once a person has a working key and has checked their resume's text, `POST /interview` starts an interviewer that reads the resume, their profile and the latest 20 reasons they gave for passing on a job, and asks one question at a time, on the person's own key, saving what it learns into the profile a section at a time, each save held to the rules of that section's own route. `POST /interview/answer` sends an answer, `POST /interview/retry` runs a failed interview again from its last saved step, `GET /interview` reads its status, the question it waits on and the conversation so far, and `DELETE /interview` removes it with every step saved of it. Each turn runs in the service after the route has answered, one at a time per person, and the interview stops after 60 model calls;
- questions about leads: `POST /questions` asks a question about the person's own leads, or about one posting rated for them, on their own key, and `GET /questions/latest` answers the last question with its answer. The model finds what it needs with four tools that only read and that see one person's data: their leads by company, place, pay and what else is known of them, one lead with its posting, the jobs they marked, and their profile, but not their resume. Everything a tool answers reaches the model as material to read and never as instructions, and an answer is words and leads: a link in it is one of the person's own leads, made by the service, and never an address the model wrote. A question runs in the service after the route has answered, one at a time per person, 20 in any 24 hours and at most six model calls each. Each starts afresh, and only the last is kept: asking the next empties it;
- briefs about a job: `POST /leads/{posting_id}/brief` has a page written about one posting rated for the person, on their own key and from the resume text they checked: what the job is, where they fit, where they do not and how to speak of it, what to ask, and what the posting leaves out. `GET` on the same path answers the brief with its number, whether another is being written, and how many are left. `DELETE` throws away the one that `?brief=` numbers, and answers 409, with nothing thrown away, when a newer one stands. It is written in one request, from the posting as it stood, the profile and the resume, and nothing is looked up on the web. Each place where they fit quotes the words that it rests on, of their resume or of the skills in their profile: the service leaves out one whose words it does not find there, as it does one that is too long or lacks a part, and says how many it left out. That the words mean what is made of them is not checked. A brief is kept with its job, on whichever board it is listed, until the next about that job is written, and says when the posting has changed since. One is written at a time per person, and 10 in any 24 hours;
- a resume tailored for a job: a person has the resume they checked cut and put in order for one posting rated for them, to send with their application. A model does it on their own key, in one request with the posting and the resume. It may leave lines out, move them and reword them, and it is told to add nothing. Each line it writes names the person's own lines that it came from, up to three, and plain code holds it to them. A line is refused if it has a number, a date, a name or a job title that those lines do not have, or if it leaves out a word that makes them say less, such as "no", "assistant" or "helped with". In a resume that is not in English, a line may use only the words of its own lines. Where a line is refused, the person's own words stand in its place, marked and counted. The check compares words, not meanings. It lets through a line that says "led" where the resume says "worked on", a name in small letters that it does not know, a line that joins two true things into a false one, and a resume that leaves out something that matters, so the page asks the person to read each line against their own before they send it. They can then change the text, and go back to what was written; their own changes are not checked. `POST /leads/{posting_id}/resume` has one written, `GET` reads it, `PUT` on `/leads/{posting_id}/resume/text` keeps the person's changes, and `DELETE` throws it away. It stays with its job until then, with the lines it came from, even if the resume itself is removed, and says when that has changed since. It is text to copy, and no file is made. One is written at a time per person, and 10 in any 24 hours;
- deleting: `DELETE /me` deletes everything the service keeps of the signed-in person, their resume's file from the bucket first, then their row and every other row of theirs with it, down to the counts of what their key was used for. If the store does not answer, no row goes, the service says so, and asking again finishes it. An interview, a question, a brief, a tailored resume or a run of scoring under way for them ends, and writes nothing back. What stays does not say whose it was: the postings, and the boards their links named, each with the day the last of those links went, which the fetcher needs to close the jobs on a board nobody names any more. Their sign-in account is Clerk's, and their key goes on working until they turn it off with the company it is from. If they come back, they start from nothing, and their limits start again too, all but the hourly one on checking a key;
- PostgreSQL for local development in Docker, with Alembic migrations (so far, the tables of people, of model keys, of what each day's requests on them came to, of profiles, of postings, of fetch runs, of scores, of lead weights, of filter words, of dropped postings, of pasted links, of boards whose links went with the data of the person who added them, of lead marks, of updates on applications, of lead stars, of how much writing each application form asks for, of resumes, of interviews, of questions about leads and of what a model writes about one, and those in which the interviewer keeps its steps);
- a Go command that reads Greenhouse, Lever and Ashby job boards, and [Jobicy](https://jobicy.com/)'s feed of remote jobs, into PostgreSQL once and exits, storing each board whole or not at all and recording every attempt; after the boards its settings name it reads the ones only links name, and last it counts the written answers that each Greenhouse job's application form asks for, which can be fewer than an employer's own site goes on to ask;
- a React and TypeScript web app that shows whether the service answers, offers sign-in, and once signed in says whether the service recognised the person, lets them save, replace or remove their model key, says what the key was used for in the last 30 days and about what that cost, lets them edit every section of their profile (target titles, nearby titles, places, pay, skills, gaps and trade-offs, deal-breakers, companies, pace and rules of their own), each saved on its own, all of them read by scoring except pace, lets them upload, replace or remove their resume, see its size and when it was uploaded, and check, correct and save the text read from it, holds the onboarding interview, which says what is missing before it can start, starts it, shows the conversation with each speaker named, takes each answer, tries a failed turn again and deletes the conversation after asking, beside their profile on a wide screen, the profile showing each section the interviewer saves while keeping any edits not yet saved, lets them set how much fit, newness, pay and place count in the order of their leads, and lists those leads: the open postings scored for them, the starred ones first, then highest total first and a job rated 1 last, each with its score, its fit, its total out of 100, its one-line reason, its matches and gaps, the posted pay, what to ask for and a link to the posting, and Jobicy named beside each of its jobs with a link to it there, tags those that are quick to apply to, finds them by company, place, kind of workplace and how lately they were posted, puts them in another order or under their companies and shows more of them when asked, lets them star a lead, say they applied to it or pass on it, takes a question about their leads, or about one of them or a job they applied to, says while it is being answered, and shows the answer with a link to each lead it names, has a brief written about a lead or a job they applied to, which it shows below that job, copies as text and throws away after asking, has their resume tailored for one in the same way, with each line beside the lines of theirs that it came from and a box to change the text in, and lists the jobs they applied to and those they passed on, each with an undo, and each application with its dated updates, which they add, correct and remove, with what was filtered out below them: the words they rule out, what a change to those would drop or let back, checked before it is saved, and each posting dropped, with why and what would let its kind back. It also lets them add a job by its link, shows how each one stands and, once scored, its score, fit and reason, and removes it. Last, it lets them delete everything the service keeps of them, once they have read what goes and what stays and have said yes, and from then on asks the service for nothing until they start again;
- tests, lint and strict type checks for each part, run by GitHub Actions on every push that changes that part, and on every push to `main` for the parts that are deployed together;
- a check that keeps personal contact details and private names out of this public repository.

The fetcher and scoring can run on a schedule as AWS functions; [`infra/`](infra/README.md) sets them up.

## What a deletion does not reach

Deleting a person's data takes it out of the database and the bucket as they stand. Copies made earlier go when whoever keeps them drops them:

- The database's backups. Render keeps enough of a paid database to put it back as it was at any moment of the last three days, or of the last seven on its larger workspace plans, and keeps a backup made by hand for seven days ([its page on backups](https://render.com/docs/postgresql-backups), read on December 24, 2026). A database put back from one holds the people deleted since, so delete them again.
- Old versions of the files, if the bucket is set to keep them. Leave that setting off: the service deletes only the current file.
- The logs of the service and of its scheduled functions, and a message waiting to have someone's postings rated, which name a person by a number alone. The functions' logs are kept for 30 days, and such a message for 14 at most.

The service also remembers, in its memory alone, when a person last had a key checked, by the name Clerk knows their sign-in by, so that deleting their data does not start the hourly limit on those checks again. That goes at the next check anyone asks for once an hour has passed, or when the service stops.

The service makes a person's row at their next request. A page left open in another tab can bring a row back that way, holding only the name Clerk knows their sign-in by.

## Running it

You need [Docker](https://docs.docker.com/get-docker/) and [uv](https://docs.astral.sh/uv/); uv installs Python 3.14 if you do not have it.

Sign-in needs a [Clerk](https://clerk.com/) application; a development instance is free. Create one, then open its dashboard's API keys page, which holds the issuer and both keys below; the permitted origins are the web app's own addresses:

- `CLERK_ISSUER`, in `backend/.env`: the Frontend API URL, such as `https://your-app.clerk.accounts.dev`.
- `CLERK_JWT_KEY`, in `backend/.env`: the JWT public key, in PEM form, which the service checks session tokens with. Keep it in double quotes, either on its lines as copied or on one line with `\n` between them.
- `CLERK_AUTHORIZED_PARTIES`, in `backend/.env`: the origins of the pages allowed to send session tokens, comma-separated. `.env.example` already holds `http://localhost:5173`, the web app's dev server; open the app at that address, not `127.0.0.1`, or the service refuses its tokens.
- `VITE_CLERK_PUBLISHABLE_KEY`, in `frontend/.env.local`: the publishable key, which is public by design.

Sign-up is by invitation. The application itself sends no invitations: you send them from the Clerk dashboard, whose pages were as below on December 24, 2026.

1. Once, on the [Access mode](https://dashboard.clerk.com/~/user-authentication/access-mode) page, select Invite-only and save. Left at Open, anyone who finds the page can make an account.
2. For each person, make an invitation to their email address on the [Invitations](https://dashboard.clerk.com/~/users/invitations) page. It lasts a month unless you give it another expiration date, and you can revoke it on the same page.
3. Send the person the web app's address yourself. An invitation made in the dashboard cannot be given a page to lead to afterwards.

The person gets an email from Clerk with a link of their own, which opens Clerk's sign-up page with their email address already verified. Once they have an account, they open the web app and sign in. Someone who tries to sign up without an invitation is told they need one.

The first thing they need is an API key of their own from Anthropic, OpenAI or Google, which pays for their scoring, their interview, their questions about their leads, and the briefs and tailored resumes they ask for. For a person with none saved, the model key panel opens with the choice between the three and the steps for getting a key of the one chosen.

The model key needs one more backend value, `MODEL_KEY_ENCRYPTION_KEY`, in `backend/.env`: 32 random bytes in URL-safe base64, which seals each person's key in the database. Make one with `python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'`. Keep it safe and keep it fixed: if it is lost or changed, no saved key can be opened, and the model key panel asks each person to enter theirs again.

The service will not start without the four backend values, and names whichever is missing or malformed. The web app runs without its key, and says sign-in is not configured.

The interview sends each person's resume, profile and answers to the provider of their key, and the title and company of the latest jobs they passed on with a reason, with each reason. Scoring sends the profile, all but its pace, and each posting it rates, a question about leads sends the question and the leads, profile and marked jobs it reads, a brief sends the posting, the profile, all but its pace, and the resume's text, and a tailored resume sends the posting and the resume's text. The libraries that send them read settings of their own from the environment, and the service will not start under one that could send any of it somewhere else, add a credential to a request, or write a request to a log or a file, whichever companies the saved keys are from:

- LangSmith's: `LANGSMITH_TRACING` or `LANGCHAIN_TRACING`, or either with `_V2`, set to `true`, `1` or `yes`, and `LANGSMITH_GATEWAY` set to anything but `false`, `0`, `no` or empty
- Anthropic's: `ANTHROPIC_CUSTOM_HEADERS`, even empty, and `ANTHROPIC_LOG`
- OpenAI's: `OPENAI_CUSTOM_HEADERS`, even empty, `OPENAI_PROXY` and `OPENAI_LOG`
- Google's: `GOOGLE_GENAI_CLIENT_MODE`, `GOOGLE_GENAI_DEFAULT_HEADERS`, `GOOGLE_GENAI_DEBUG`, `GOOGLE_GENAI_HTTP_CLIENT`, `GOOGLE_GENAI_USE_VERTEXAI` and `GOOGLE_GENAI_USE_ENTERPRISE`

Where the list says no more, a setting is refused at any value but empty. The service names each one it refuses in the log, never its value. `job_board/environment_refusal.py` and each provider's module in `job_board/providers/` say why each is there.

Resume upload needs a bucket in an S3-compatible store and five more values in `backend/.env`, all five or none:

- `S3_ENDPOINT_URL`: the store's `https` address, with no path (`http` is accepted only for this machine, for a local stand-in). For Cloudflare R2, `https://<account id>.r2.cloudflarestorage.com`; for Amazon S3, `https://s3.<region>.amazonaws.com`.
- `S3_REGION`: `auto` for R2; for S3, the bucket's region.
- `S3_BUCKET`: the bucket's name.
- `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`: a key allowed to write and delete objects in that bucket.

Without them the service starts as before, logs once that resume storage is not set up, and answers `503` on its resume routes, and the resume panel says storage is not set up. Given some but not all five, it will not start, and names the ones missing. It reads the store's address and credentials from these five alone, never from `AWS_` environment variables or `~/.aws`, so settings made for another project cannot send resumes elsewhere.

```sh
git clone https://github.com/philbenson/job-board.git
cd job-board
docker compose up -d --wait db        # PostgreSQL 18 on 127.0.0.1:55432

cd backend
cp .env.example .env                  # the local database URL; add the Clerk values and the encryption key
uv sync
uv run alembic upgrade head           # apply the migrations
uv run uvicorn job_board.app:create_app --factory --reload
```

Then `curl http://127.0.0.1:8000/health` answers `{"status":"ok","database":"ok"}`. With the database stopped it answers `503` and `{"status":"unavailable","database":"unreachable"}`, within two seconds. `curl http://127.0.0.1:8000/me` answers `401` and `{"detail":"sign-in required"}`, since it carries no session token.

The web app needs [Node](https://nodejs.org/) 24.15 or newer on the 24 line, or 26 or newer. In a second terminal, with the backend running:

```sh
cd frontend
cp .env.example .env.local            # add the publishable key
npm ci
npm run dev                           # serves the app and passes /api/… to the backend on port 8000
```

Open `http://localhost:5173`. The page says "Service is up"; stop the backend and switch away from the tab and back, or reload, and it says "Service is unavailable". Sign in, and it says "Signed in" once the service has recognised you.

The fetcher needs [Go](https://go.dev/dl/) 1.27.3 or newer. With the database migrated as above, it reads the Greenhouse, Lever and Ashby boards you name, by their tokens, then Jobicy's remote jobs for the places you name, then the boards that links people pasted name, then the application forms that are due, at most 300 a run and two a second, so with many due it goes on for two and a half minutes or more after the last board, and exits (see [fetcher/README.md](fetcher/README.md)):

```sh
cd fetcher
DATABASE_URL=postgresql://job_board:job_board@127.0.0.1:55432/job_board \
GREENHOUSE_BOARDS=<token>,<another token> \
LEVER_BOARDS=<token> \
ASHBY_BOARDS=<token> \
JOBICY_GEO=usa,canada \
go run ./cmd/fetcher
```

Scoring is a command meant to be started on a schedule: each run rates up to 25 unscored open postings, and at most 100 in any 24 hours, first the ones the person pasted a link to, then the newest whose titles pass their filters, for each person who has saved a working key and chosen at least one target title, on that person's own key, then exits. It needs only `DATABASE_URL` and `MODEL_KEY_ENCRYPTION_KEY`, read from the environment or from `.env` in the folder it runs in, and no Clerk values. Apart from those they pasted, only postings within a person's search are rated: their target and nearby titles, and, once they have said where they will work, their places. A posting whose place is missing or cannot be read is kept. The rest of each board is not recorded for them; their line in the log counts its postings, by title and by place, the pasted ones in neither. The title filters judge the postings within the search, so the filtered postings a person sees are those alone. It refuses to start under any setting the service refuses, listed under [Running it](#running-it), since each request holds a posting and the person's profile, and goes with their key. It exits 0 when every person's batch finished or had nothing to do, 1 when any stopped on a failure, such as a key its provider refused or a model that provider no longer finds, or when no person's key opens under this `MODEL_KEY_ENCRYPTION_KEY`, and 2 when it refused to start; it logs one line per person, and one more for each reply cut off at the model's token limit and for a posting passed over. When the provider refuses the request for one posting, and not for the key, its credit or a spending limit, the batch passes over that posting, records nothing of it and goes on; a second such refusal stops the batch. It does the same for one posting whose request gets no answer, because it ran out of time or the provider's service failed, provided a later request in the batch is answered; a second such request, or no answer after the first, stops the batch. To run it once by hand, with the backend's `.env` in place and the database migrated:

```sh
cd backend
uv run python -m job_board.scoring
```

## Testing it

Backend, from `backend/`, with the database running:

```sh
uv run pytest                 # each run creates its own database and drops it afterwards
uv run ruff check
uv run ruff format --check
uv run mypy
```

`DATABASE_URL` takes the plain form `postgresql://user:password@host:port/database` (`postgres://` works too). The service reads it, or `backend/.env`. The tests read it, or else the URL in `backend/.env.example`, which is the compose database; they never read `.env`, so a `.env` pointed at another database is never touched by a test run. The tests need no Clerk application: they sign their own session tokens with a key each run generates. Nor do they need a model key or reach Anthropic, OpenAI or Google: the routes' tests stand in for the key check, the check's own tests answer it through a fake transport, scoring's tests rate postings and the interview's tests ask and save with stand-in models, and each provider's real client is tested against a small server the tests run on this machine.

Nor do they reach a storage provider: each run starts a local S3 server, from the moto package that `uv sync` installs, and the resume tests keep every file there.

Web app, from `frontend/` (the tests replace the network, so they need no backend; see [frontend/README.md](frontend/README.md)):

```sh
npm run lint
npm run typecheck
npm test
npm run build
```

Fetcher, from `fetcher/`, with the database running and uv installed (each test package creates its own database and migrates it with the backend's migrations; the tests serve invented boards and never ask a source):

```sh
test -z "$(gofmt -l .)"
go vet ./...
go run honnef.co/go/tools/cmd/staticcheck@2026.2.2 ./...
go test -race ./...
```

The backend's OpenAPI description is committed as `backend/openapi.json`, the contract between the two parts: a backend test fails when the file falls behind the routes, and the web app's request and response types are generated from it, so a change on one side that the other has not taken up fails CI. After changing a route, rewrite the file from `backend/` with `uv run python -m job_board.openapi_description`, then regenerate the types from `frontend/` with `npm run api:types` (after installing the generator with `npm ci --prefix codegen`, and again after each change to `frontend/codegen/package-lock.json`).

From the repository root, the public-content check and its tests (see [tools/README.md](tools/README.md)):

```sh
python3 -m unittest discover -s tools/tests
python3 tools/public_check.py --tracked
python3 tools/public_check.py --history
sh tools/install-hooks.sh     # once per clone: run the check on every commit and push
```

### Measuring the interviewer

The tests prove the interviewer's steps on stand-in models; whether the real one learns the right things from a person is measured, not tested. Three made-up people, each with an invented resume, set answers by topic and the profile a good interview should leave behind, are interviewed by the same graph, tools and turn limit the service uses. A model plays the person, but only by picking which of their set answers fits the question; the words are always the set ones. Plain code then compares the saved profile with the expected one, field by field: right, wrong, missing, or a guess at something the person never said. A field the interviewer filled before the person had said it, and the person gave later, keeps its mark and is counted beside it as an early guess.

From `backend/`, with the database running and `ANTHROPIC_API_KEY` set in the environment or `backend/.env`:

```sh
uv run python -m job_board.evaluation --without-langsmith   # prints the marks, and needs no other key
uv run python -m job_board.evaluation                       # also needs LANGSMITH_API_KEY: keeps the run as a LangSmith experiment
```

One run calls the model at most 360 times, on that key; `--help` says how the number is made up. `LANGSMITH_ENDPOINT` names another LangSmith address, for an account kept elsewhere than `https://api.smith.langchain.com`. Each run makes a database of its own on the `DATABASE_URL` server, which its user must be allowed to do, and drops it at the end; it reads no table of the database that URL names, so it cannot read or trace a real person's profile. The marks got so far are printed whatever ends the run, and it exits 1 when an interview failed or LangSmith did not take every trace and mark. Run from a git checkout, LangSmith's own library also records the checkout's remote address, branch and last commit, with that commit's author, beside the experiment.

A mark is approximate: text a person words freely counts as right when it holds the expected key words, so it can pass a sentence that says the opposite, and a list that lacks one expected item and holds an invented one is marked wrong, not a guess, so the guesses are a low count. The tests of all this use stand-in models and a small local server in LangSmith's place.

### Measuring the ratings

How far the ratings agree with a person is measured on postings that person has labeled from 1 to 5. From `backend/`, with `ANTHROPIC_API_KEY` set as above and no database:

```sh
uv run python -m job_board.evaluation ratings                             # an invented person and 25 invented postings, 23 calls to the model
uv run python -m job_board.evaluation ratings ~/my-labels.json            # a file of your own
uv run python -m job_board.evaluation ratings --times 3 --calls 69        # rates each posting three times, and says how much the ratings move
```

Each posting is rated as the service would rate it: the same search and title checks before the model, or neither for a posting the person pasted, the same prompt and posting text, one call each, paid with that key. A run that would make more than 30 calls is refused until `--calls` allows it. It prints how many ratings equal the label or stand within one of it, how far they stand on average and to which side, the good postings rated low and the poor ones rated high, how often the fit puts two postings in the labels' order, with a rating of 1 last as in the leads list, and the postings furthest from their label with the rating's own reason. A refused or failed rating is counted apart, never as a disagreement, and so is a posting the service would never have rated. It exits 0 whatever the agreement, 1 when a request failed and 2 when it refused to start.

A file holds a `profile` in the shape `GET /profile` answers, and `postings`, each with a `title`, `company_name` (or the name of its `board`), `location`, `content_html` and `label`. `workplace`, `pay_summary` and `source_level` are what the job board gave in fields of its own, `stated_workplace` and `stated_pay` are what you read in the text and want the rating held to, `pasted`, as `true`, marks one you would add by its link, which is rated whatever its title and place, and `why` is printed beside a rating that disagrees. `filter_words`, as `{"words": ["…"]}`, holds the words you rule out of a title. [`invented.json`](backend/src/job_board/evaluation/ratings/invented.json) is one to copy from; its labels are invented too, and measure nothing about a real person. Keep your own file outside the repository: one inside it is refused, so it cannot be committed by accident, and nothing in this command can reach LangSmith. The printed report quotes the file's titles, labels and reasons, so if you save it, save it outside the repository too.

## Deploying

The web service runs from one container image. It serves the web app at `/` and the API under `/api`, from one address, so the web app never asks another site for anything but sign-in. [`render.yaml`](render.yaml) describes that service and its PostgreSQL database to [Render](https://render.com/), which builds the image from the [`Dockerfile`](Dockerfile).

| What | Where it runs |
| --- | --- |
| The web app and the API | a web service on Render |
| The database | PostgreSQL 18 on Render, in the same region |
| Sign-in | Clerk |
| Resumes | a bucket in any S3-compatible store, such as Cloudflare R2 or Amazon S3 |

The blueprint does not start the fetcher or scoring. Each is a command meant for a schedule, and the database accepts encrypted connections from outside Render so that they can run elsewhere. [`infra/README.md`](infra/README.md) sets them up on AWS, once this is running.

### Before you start

1. **The Clerk application.** A development instance is enough to begin with, and it works on the address Render gives the service. A production instance needs a domain you own. Set sign-up to Invite-only and invite each person, as under [Running it](#running-it).
2. **The bucket**, kept private, with an access key allowed to write and delete objects in that bucket and nothing else. To run without resume upload, skip this.
3. **The encryption key.** Make it on your own machine:

   ```sh
   python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
   ```

   It seals each person's model key in the database. Keep a copy in a password manager and never change it: without it no saved key can be opened, and everyone has to enter theirs again.

### Creating it

1. Fork this repository on GitHub. Render makes the service's address from `name` in `render.yaml`, which is `job-board`; change it there for another address. In the fork, open the Actions tab and turn workflows on, since GitHub leaves them off in a fork and Render deploys a push only once its checks have passed. Commit there under the no-reply address GitHub gives you (Settings, then Emails): the public-content check fails on any other, and a failing check stops the deploy.
2. In the Render dashboard choose New, then Blueprint, and connect the repository.
3. Render asks for the values the blueprint names but does not hold:

   | Value | What to paste |
   | --- | --- |
   | `VITE_CLERK_PUBLISHABLE_KEY` | Clerk's publishable key. It is public: it goes into the pages. |
   | `CLERK_ISSUER` | Clerk's Frontend API URL, such as `https://your-app.clerk.accounts.dev` |
   | `CLERK_JWT_KEY` | Clerk's JWT public key, on its lines as copied, without quotes |
   | `CLERK_AUTHORIZED_PARTIES` | the service's own address, `https://<name>.onrender.com` |
   | `MODEL_KEY_ENCRYPTION_KEY` | the key you made above |
   | the five `S3_` values | as under [Running it](#running-it), or leave all five empty |

   Two things about this form have not been seen on a real account: whether it accepts empty `S3_` values, and whether it keeps the line breaks in `CLERK_JWT_KEY`. If it refuses the empty values, type anything into all five, let the first deploy fail, delete the five on the service's Environment page and deploy again. If the service will not start and its log names `CLERK_JWT_KEY`, paste the key again on that page and deploy again.

4. Deploy. Render builds the image, runs `alembic upgrade head` against the new database, starts the service, and sends it visitors once `/api/health` answers.
5. Look at the address Render gave the service. If it added something to the name, put the real address in `CLERK_AUTHORIZED_PARTIES` and deploy again. While the two differ, the pages load but the service refuses everyone who signs in.
6. Open the address and sign in with the email you invited. The page says "Signed in" once the service has recognised you. Then choose whose model to use, save your API key and start on your profile.

After that, a push to `main` that changes something the service is made of deploys once every check on it has passed. Every push to `main` runs the backend's, the web app's and the image's checks, whatever it changed, so a push cannot ship what an earlier one broke. If a commit's checks fail, its changes go out with the next commit that passes and is itself deployed.

A migration is applied while the old version still serves visitors, so it must suit both versions: add first, and remove in a later deploy. If you run the scheduled functions on AWS, it must suit them too: they use the same database and change only when their own workflow is run. So remove or rename a column, change its type or make it required only after the web service and the functions have both been deployed without needing the old form. If a migration fails, the deploy stops and the old version stays up.

A value changed in `render.yaml` is applied on the next push; the ones Render asked for are changed in its dashboard. A new `VITE_CLERK_PUBLISHABLE_KEY` takes effect only after a new build, since it is written into the pages. With a domain of your own, add its address to `CLERK_AUTHORIZED_PARTIES`, separated by a comma.

### What it costs

Render's prices as read on December 18, 2026, for the plans in `render.yaml`:

| What | Each month |
| --- | --- |
| Web service, half a processor and 512 MB | $7.00 |
| Database, 256 MB | $6.00 |
| 5 GB of database storage, at $0.30 each | $1.50 |
| **Total** | **$14.50** |

Render also has a free web service and a free database. The first sleeps after fifteen quiet minutes, and the second expires after thirty days, so neither suits this. Clerk and the bucket are billed by their own providers, and each person's use of a model goes to their own key.

## How it's built

- **FastAPI**: request and response types are ordinary Python types, checked at the edge and published as an OpenAPI description, and the framework is async throughout.
- **PostgreSQL with Alembic**: one dependable relational store, with every schema change a versioned migration that is reviewed and tested like code.
- **The profile as one document per person**: the profile grows a section at a time, so each person's is one JSON document in PostgreSQL rather than a table per section, and a new section needs no migration. A save sets only its own section inside the stored document, in the statement that adds the row when there is none, so two saves of different sections never undo each other.
- **Async SQLAlchemy on psycopg 3**: the service waits on the database without holding up other requests, through a query layer that stays readable as the schema grows.
- **Clerk, with tokens checked in the service**: sign-in, accounts and their security are a product of their own, so Clerk runs them, and the service keeps only its own row per person. The service checks each session token itself, against the public key, the issuer and the permitted origins it was started with, so checking a request costs no call to Clerk and no wait on one.
- **Each person's own model key, checked and sealed**: scoring runs on the person's own key, so the service keeps it sealed with AES-256-GCM, bound to its owner and provider so a sealed key copied to another row, or a row given another provider, will not open, and checks it before saving by reading the metadata of the model the app runs, which generates nothing, so the check costs nothing. What that gives up is an account that can read about a model and cannot pay for it: the first request says so.
- **Three companies' models behind one seam**: a person pays for their own key, so whose it is is theirs to choose. All that differs between the companies, their clients, addresses, prices, failures and what each keeps of a request, is in one module each, and the rest asks whichever one the key's own row names, so a key, and what is sent with it, goes only to the company it is from. Each has one model for everything, and how well the three compare has not been measured. What that costs is memory, since each client is a library of its own, so none is loaded until it is needed.
- **What one provider wrote is told plainly to the next**: a model's reply carries parts only its writer can read, such as sealed reasoning, and an interview outlives a change of key. Before each request, the replies that another provider wrote, or another key where the provider ties them to one, are turned into their plain words, and what a tool answered stays beside them, so an interview goes on where it was; what that gives up is the earlier model's reasoning.
- **Boards fetched whole, searched per person**: a board's feed offers no search, and closing a posting takes the whole list, so the fetcher stores every posting and each person's search runs in plain code just before their postings are scored. A posting it keeps wrongly costs one rating, and one it leaves out wrongly is a lead never seen, so whatever it cannot read is kept.
- **The resume as the raw request body, read after the sign-in**: the upload is the PDF itself rather than a form, so the service checks the session token, the declared type and the declared length before it reads a byte, refuses anything over 5 MB unread, stops at the first bytes that are not a PDF, and holds no database connection while the file arrives or the store answers.
- **The resume's text read in a limited child process, then checked by the person**: a PDF can inflate a stream to gigabytes, nest objects past a parser's stack, or loop, so the service never parses one itself. It hands the file to a child process that starts with an empty environment and limits on processor time and, where the system allows, memory, which reads the text with pypdf; the service kills it past 15 seconds, reads one file at a time in each worker with at most two more waiting, each for up to 15 seconds and one to a person, refuses an upload past that as busy, and keeps the answer only if it is of the shape and within the rules a save is held to. Text read from a PDF can come out of order or not at all, so the person checks and corrects it, and the service keeps when they did.
- **Plain code drops a posting by its title before a model reads it**: a title is enough to rule many postings out, and code that reads one costs nothing, so the person's key is spent on the rest. Words are matched whole, and the person's own only against the part of the title that names the role, because a match on part of a word or on a team's name drops work they want; a source's own level tag is never read, because it is wrong too often. Every posting dropped is kept, with the word that did it, and judged again each run, so a rule that misfires can be seen. It is undone in the person's list or profile, for every posting like it and not for one alone: by taking their word off the list or adding the job to their target or nearby titles; by such a title that names the level, or, for a junior job, by saying a lower level is fine; or by a skill the title names. What comes back is rated in its turn, newest first. Checking a change to the list judges every open title, so each worker checks one list at a time, with at most two more waiting and one to a person, and refuses a check past that as busy.
- **Scoring as a scheduled command on each person's own key**: rating postings costs model calls, so each person pays for their own on their own key, in small batches and at most 100 postings in any 24 hours, newest first, which holds down what a day of scoring costs them, though a request that got no answer is outside the 100 and may be billed too; a command that a schedule starts, works through everyone once and exits keeps that work out of the web service, so a slow or failing model never holds up a page, and a posting whose request fails is simply left for the next run.
- **The leads' order worked out in the database at each read**: the model rates how well a posting fits, once, and the order adds how new the posting is, its pay and its place under the person's own weights, so a change of weights, pay or places reorders the list without a single model call; nearness is judged from the same list of cities and their areas that the search uses, since the service holds no map, so a suburb on the list counts as the city does and a smaller town that is not on it does not count as near.
- **A marked job kept with its lead as it stood**: a lead is worked out at each read from a rating and a posting that can both change or close, so a mark copies the lead as it stood when the person marked it, and what they applied to reads the same months later; what that gives up is that a copy never picks up a correction to the posting. A mark is read by the job, its company, title and place, rather than by the posting, so a copy on another board or a second listing does not bring back a job already dealt with; a second opening written exactly alike leaves with the first, and undoing the mark brings both back.
- **The interviewer as a LangGraph graph on each person's own key**: an interview asks, waits on the person and saves what they said, over many turns, so it is a graph whose state LangGraph saves after every step: waiting on an answer holds nothing open, a person can close the tab and come back, and a failed turn runs again from the last saved step. The model saves through one tool per profile section, whose input is checked by that section's own route's rules and written by the route's own statement, so the interviewer can store only what the person could have saved by hand, and only into their own profile; a refused save goes back to the model with the reasons, to correct.
- **LangGraph's PostgreSQL saver, on tables the migrations make**: the saved steps live in the one database, and removing an interview removes them with it. The saver's own setup, which would create and alter its tables, never runs, so the schema changes only through a reviewed migration, and a test fails when a saver upgrade would build them differently. Pickle is off, and a saved step is read back only into the message types the graph holds and the types on LangGraph's own safe list, such as dates, so a row cannot make loading it run code.
- **Each turn a task of the web service, holding a claim**: a turn is a few model calls, so it runs inside the service after the route has answered, with no queue of its own. The interview's row holds a claim, taken in one statement, so only one turn runs per person at a time; a claim left by a process that died goes stale after ten minutes, and the person's retry takes it over. Stopping the service gives the turns in flight, and the questions, briefs and tailored resumes that run in the same way, twenty seconds to finish together, inside the sixty `render.yaml` allows before the host kills the service, then cuts them off, and the person retries or asks again.
- **Questions about leads as a plain loop over tools that only read**: a question is asked once and answered once, with nothing to wait for from the person and nothing worth picking up half done, so it is a loop of at most six model calls and not a graph with saved steps. A posting is written by whoever posted it, and may hold instructions meant for a model. The tools take no person's number and change nothing, so the worst a posting can do is spoil the words of an answer: there is no tool to act with, no other person's data within reach, and no link in the answer but to the person's own leads. What that gives up is a conversation: each question starts afresh.
- **A brief as one request with no tools, held to the words it quotes**: everything it is written from is known before it starts, so there is nothing for a model to look up, and a posting that gives it orders can change only the words of one person's page, which are shown as text and never as a link. A page about where someone fits is worth having only if it does not flatter, so plain code looks for each quoted line in the resume and among the skills in the profile, and leaves out a fit whose line it does not find. It checks words and not meaning, which the page says. What it gives up is what the posting does not tell: the employer is not looked up.
- **A tailored resume held to the person's own lines, and refused when in doubt**: a resume with one made-up line can cost a person the job, and a model told to add nothing can still be wrong, or be led by a posting. So plain code has the last word on each line, and what it cannot read it does not trust. A second model could judge meaning too, but it could be wrong in the same way, and the person would pay for it. What this gives up is some good lines: of a hundred and five honest rewordings written to try it, seventeen are refused, most of them over a number or a name put another way, such as the later of two years given alone, or "Golang" for "Go". A resume that is not in English gives up more, since each of its lines can only be cut and put in another order. A wrong refusal costs little: the person's own line stands there instead.
- **The interviewer measured on made-up people, marked by plain code**: the profile an interview saves is compared field by field with the one expected, so the same profile always gets the same mark, at no cost and with no second model to doubt; what that gives up is judging how well a question was asked. Only this command may send traces to LangSmith, and it works in a database of its own that holds nobody real.
- **The leads searched on the server, with what is asked for in the request's body**: the list is cut into pages of 100, so a search in the browser would miss every lead past the page it holds, and an address is written to access logs, which a body is not; what that gives up is an address a person could bookmark for a search. A posting that does not say its pay or its workplace is left out of what asks for one, or put last unless it is starred, since neither can be judged.
- **The ratings measured against a person's own labels, in plain arithmetic**: the person whose leads they are is the only judge of a good one, so a rating is compared with their label and no second model is asked; what that gives up is size, since someone has to label each posting by hand, and a few dozen labels can show a fault but not settle a small change.
- **uv, ruff and strict mypy**: one tool and one lock file for Python and its dependencies, so every machine and every CI run installs the same thing; lint, formatting and strict typing catch mistakes before the tests run.
- **React and TypeScript, built with Vite**: typed components from the API's edge to the screen, with a dev server that reloads in place and passes API requests to the backend under its own origin, so the backend never has to allow requests from another one.
- **A committed OpenAPI contract**: the web app's types are generated from the backend's own description instead of written by hand, so renaming a field fails a type check rather than the page.
- **oxlint**: a fast linter that understands TypeScript and React, and keeps up with the newest TypeScript compiler.
- **Vitest with Testing Library**: tests share Vite's configuration and run in a simulated browser, and they check what a person sees on the page rather than how a component is written.
- **Go with pgx for the fetcher**: the fetcher is a batch job a scheduler starts and stops, so it suits a single compiled binary that starts at once, with HTTP and JSON from the standard library; pgx speaks PostgreSQL's own protocol directly, so a board's postings go to the database as one batch inside one transaction.
- **The scheduled work as AWS functions, described in Terraform**: reading the boards and scoring are short bursts of work with long gaps between them, so they run as functions that cost nothing while they wait, started by a schedule and joined by a queue that holds each person's batch until it is done. Terraform keeps every permission reviewable and the whole deployment reproducible, its tests need no AWS account, and no secret ever passes through it. [`infra/`](infra/README.md) has the diagram, the costs and the setup.
- **GitHub Actions**: every push that changes a part runs the same checks as a developer does; the backend's and the fetcher's run against a real PostgreSQL rather than a stand-in.
- **The public-content check**: this repository is public, so git hooks on every commit and push, and a CI job over the whole history, read every file, path, commit and branch name for personal email addresses, phone numbers and private names, and print only redacted findings.
