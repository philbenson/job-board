# job-board

A job board that reads postings for you. You describe the work you want, and it fetches postings, drops those you ruled out, has a model score the rest against your profile, and puts the best matches first.

- **Reads whole job boards** on Greenhouse, Lever and Ashby, and Jobicy's feed of remote jobs.
- **Runs on your own key** for Anthropic, OpenAI or Google, which it keeps sealed. You pay for what it does.
- **Interviews you** about your resume and the work you want, and fills in your profile.
- **Drops what you ruled out**, by title and place, before a model reads anything.
- **Lists your leads** by fit, newness, pay and place, weighed as you choose, with a reason for each score.
- **Answers questions** about your leads, and writes a brief about any one of them.
- **Tailors your resume** to a job, and keeps your own words wherever it cannot trace the new ones to them.
- **Deletes everything** it keeps of you when you ask, but for [the few things it cannot reach](docs/personal-data.md#what-a-deletion-does-not-reach).

## Where it stands

It is early. All of the above is built, and its tests run on stand-in models. Two things to know:

- **How good the scores are is not known yet.** How well any of the three companies' models rates a posting has not been measured. [The commands that measure it](docs/measuring.md) are here, for Anthropic's model.
- **Nothing runs by itself at first.** Fetching and scoring are commands that need a schedule. [The scheduled functions](infra/README.md) set one up on AWS, which fetches once a day and looks for postings to score every fifteen minutes.

## The parts

```
 a person <---> web app <---> service <------> database <----> fetcher
                frontend/     backend/            ^            fetcher/
                                 |                |               ^
                                 v                v               |
                          model providers <--- scoring        job boards
                                               backend/
```

[How the parts fit together](docs/architecture.md) has the whole picture, and what each part hands to the next.

## Try it

You need [Docker](https://docs.docker.com/get-docker/), [uv](https://docs.astral.sh/uv/) and [Node](https://nodejs.org/) 24.15 or newer on the 24 line, or 26 or newer. The values for sign-in below are made up, so you can look around but not sign in.

```sh
git clone https://github.com/philbenson/job-board.git
cd job-board
docker compose up -d --wait db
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

Then, in a second terminal, from the repository's folder:

```sh
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`, and the page says "Service is up". [Getting started](docs/getting-started.md) goes on from there, to signing in and a first scored lead.

To start both again later, run the last line of the first block in `backend/` and that of the second in `frontend/`. The first block pasted again would write a new `.env`, with another encryption key.

## Where to start

| You want to | Read |
| --- | --- |
| run it on your own computer, up to a first lead | [Getting started](docs/getting-started.md) |
| know what each feature does, with its rules and limits | [What the job board does](docs/what-it-does.md) |
| know what is kept of a person, and what a model is sent | [Personal data](docs/personal-data.md) |
| run one for yourself and the people you invite | [Deploying](docs/deploying.md), then [the scheduled functions](infra/README.md) |
| read the code | [How the parts fit together](docs/architecture.md) |
| run or test one part of it | that part's own page: [the backend](backend/README.md), [the web app](frontend/README.md), [the fetcher](fetcher/README.md) or [the repository's tools](tools/README.md) |
| change the code, and know every place to touch | [Changing the code](docs/changing-the-code.md) |
| know how good the interviewer and the ratings are | [Measuring the models](docs/measuring.md) |

## Why it is built this way

- **Plain code reads first.** A title and a place rule many postings out at no cost, so your key is spent on the rest.
- **The order needs no model.** The database works it out from the scores at each read, so changing a weight costs nothing.
- **A model that answers questions can only read.** A posting may hold orders meant for it, and the worst they can do is spoil an answer.
- **A tailored line is refused when in doubt.** One made-up line can cost you a job, so plain code has the last word on each.
- **An interview is saved after every step.** You can close the page, come back, and go on where you were.

[Design choices](docs/design-choices.md) has the rest, and what each one gives up.
