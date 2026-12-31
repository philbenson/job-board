# job-board

A job board that reads postings for you. You describe the work you want, and it fetches postings, drops those you ruled out, has a model score the rest against your profile, and puts the best matches first.

- **Reads whole job boards** on Greenhouse, Lever and Ashby, and Jobicy's feed of remote jobs.
- **Takes the jobs you add yourself**, such as one that a recruiter wrote to you about, and ranks them with the rest.
- **Runs on your own key** for Anthropic, OpenAI or Google, which it keeps sealed. You pay for what it does.
- **Interviews you** about your resume and the work you want, and fills in your profile.
- **Drops what you ruled out**, by title and place, before a model reads anything.
- **Lists your leads** by fit, newness, pay and place, weighed as you choose, with a reason for each score.
- **Keeps your notes and documents** beside a job, and what happened since you applied.
- **Answers questions** about your leads, and writes a brief about any one of them.
- **Tailors your resume** to a job, and keeps your own words wherever the new ones hold a number, a name or a job title that yours do not.
- **Deletes everything** it keeps of you when you ask, but for [the few things it cannot reach](docs/personal-data.md#what-a-deletion-does-not-reach).

## Where it stands

It is early. All of the above is built, and its tests run on stand-in models. Two things to know:

- **How good the scores are is not known yet.** How well a model of Anthropic, OpenAI or Google rates a posting has not been measured. [The commands that measure it](docs/measuring.md) are here, for Anthropic's model.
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

With Docker, uv and Node on your computer, three blocks of commands start the database, the service and the web app: [look around without an account](docs/getting-started.md#look-around-without-an-account). The settings for sign-in are made up, so you can look around but not sign in. The same page then goes on to signing in and a first scored lead.

## Where to start

| You want to | Read |
| --- | --- |
| run it on your own computer, up to a first lead | [Getting started](docs/getting-started.md) |
| know what each feature does, with its rules and limits | [What the job board does](docs/what-it-does.md) |
| know what is kept of a person, and what a model is sent | [Personal data](docs/personal-data.md) |
| put it on a server, for yourself and the people you invite | [Deploying](docs/deploying.md), then [the scheduled functions](infra/README.md) |
| read the code | [How the parts fit together](docs/architecture.md), with [the glossary](docs/glossary.md) for the words that mean something of their own here |
| run or test one part of it | that part's own page: [the backend](backend/README.md), [the web app](frontend/README.md), [the fetcher](fetcher/README.md) or [the repository's tools](tools/README.md) |
| change the code, and know every place to touch | [Changing the code](docs/changing-the-code.md) |
| know how good the interviewer and the ratings are | [Measuring the models](docs/measuring.md) |

## Why it is built this way

- **Plain code reads first.** A title and a place rule many postings out at no cost, so your key is spent on the rest.
- **Putting the leads in order needs no model.** The database works out their order each time the list is read, so changing how much fit, newness, pay or place counts costs nothing.
- **A model that answers questions can only read.** A posting may hold orders meant for it, and the worst they can do is spoil one answer and use up the six requests a question may make on your key.
- **A line of a tailored resume is refused when plain code finds something in it that your own lines do not hold**, such as a number, a name or a job title. One made-up line can cost you a job, so the model does not have the last word.
- **An interview is saved after every step.** You can close the page, come back, and go on where you were.

[Design choices](docs/design-choices.md) has the rest, and what each one gives up.
