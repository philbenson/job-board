# Measuring the models

The tests prove the code with stand-in models; how well a real model does its work is measured, by the two commands on this page. It is for whoever changes [the interviewer](what-it-does.md#the-interview), a model that fills in a profile by asking, or [the ratings](what-it-does.md#scoring) of postings, or wants to know how good either is.

| Command, from `backend/` | What it measures | What it needs |
| --- | --- | --- |
| `uv run python -m job_board.evaluation --without-langsmith` | what the interviewer learns from three made-up people | the database, and `ANTHROPIC_API_KEY` |
| `uv run python -m job_board.evaluation` | the same, and keeps the run in LangSmith | `LANGSMITH_API_KEY` too. Read [What LangSmith gets](#what-langsmith-gets) first |
| `uv run python -m job_board.evaluation ratings` | how far the ratings agree with labels a person gave | `ANTHROPIC_API_KEY` |

Each run makes real requests and is paid on the key you give it, which goes in the environment or in `backend/.env`. [Getting started](getting-started.md) sets up `backend/` and the database. Both commands, the interviewer's and the ratings', measure Anthropic's model alone. How the models of Anthropic, OpenAI and Google compare has not been measured, and neither has how well any of them rates a posting for a real person.

Both exit in the same way:

| Exit code | What it means |
| --- | --- |
| 0 | the run finished, whatever it found |
| 1 | an interview or a request failed, or [LangSmith](#what-langsmith-gets) did not take every trace and [mark](#measuring-the-interviewer) |
| 2 | the command refused to start, and says why |

Each report opens on a line that says what was measured: the model, its effort, the day, and eight characters that stand for the instructions it was given. The characters stay the same when anything but the instructions changes, such as the description of a tool.

## Measuring the interviewer

```sh
uv run python -m job_board.evaluation --without-langsmith   # prints the marks alone
GIT_DIR=/dev/null uv run python -m job_board.evaluation     # keeps the run as a LangSmith experiment too
```

`GIT_DIR=/dev/null` hides the checkout from git for the one command. Without it, LangSmith is also sent the checkout's remote address, and the name and email address of its last commit's author.

One run makes at most 360 requests: three people, each with up to 60 replies of the interviewer's and as many small requests that pick the person's answers.

**How it works.** Each made-up person has an invented resume, answers set by topic, and the profile that a good interview should leave behind. The same steps, tools and turn limit that the service uses interview them. A model plays the person, but only by picking which of their set answers fits the question, so the words are always the set ones.

**What it prints.** Plain code compares the profile saved with the one expected, field by field, and marks each one:

- right;
- wrong;
- missing;
- a guess, at something the person never said.

Beside those it counts early guesses. An early guess is a field that the interviewer filled before the person had said it, and that the person gave later; it keeps its mark all the same. The marks got so far are printed whatever ends the run. Once the key itself is refused, or its account has no credit left, nobody else is interviewed. A person with no marks, because their interview broke or was never reached, is named under the printed table of marks, whose overall line leaves them out.

**What a mark is worth.** A mark is approximate, in two ways:

- A text that a person words freely counts as right when it holds the expected key words, so it can pass a sentence that says the opposite.
- A list that lacks one expected item and holds an invented one is marked wrong, not a guess, so the count of guesses is low.

The marks cannot say how well a question was asked. Only a first interview is measured, of a person with no profile yet. The service also interviews people who come back, and shows the interviewer their saved profile and the latest jobs that they passed on with a reason.

**Where it works.** Each run makes a database of its own on the server that `DATABASE_URL` names, which its user must be allowed to do, and drops it at the end. It reads no table of the database that the address names, so it cannot read a real person's profile or send one to LangSmith.

### What LangSmith gets

[LangSmith](https://www.langchain.com/langsmith) is a service that keeps traces, which say what a model was sent and what it answered, so that runs can be compared. Only the interviewer's measurement is allowed to send anything to it. Run from a git checkout, LangSmith's own library also records the checkout's remote address, its branch and its last commit, with the name and the email address of that commit's author. Each run carries the platform and the version of Python too. To send nothing of the checkout, put `GIT_DIR=/dev/null` in front of the command, as under [Measuring the interviewer](#measuring-the-interviewer).

Every trace is sent whole, but for the folders of this computer, which are taken out of the traceback of a failed step. `LANGSMITH_ENDPOINT` names another address, for an account kept elsewhere than `https://api.smith.langchain.com`.

A run kept in LangSmith refuses to start under a variable that would send a trace, or part of one, anywhere else. Each is refused under the older prefix `LANGCHAIN_` too:

| Variable | What it would do |
| --- | --- |
| `LANGSMITH_RUNS_ENDPOINTS` | send every trace to other addresses, and none to the experiment |
| `LANGSMITH_WORKSPACE_ID` | keep the run in another workspace than the key's own, so use a key made for one workspace |
| `LANGSMITH_FAILED_TRACES_DIR`, `LANGSMITH_TEST_CACHE` | keep in files what LangSmith did not take, or what it is sent |

## Measuring the ratings

```sh
uv run python -m job_board.evaluation ratings                        # an invented person and 27 invented postings
uv run python -m job_board.evaluation ratings ~/my-labels.json       # a file of your own
uv run python -m job_board.evaluation ratings --times 3 --calls 75   # rates each three times, and says how much the ratings move
```

This opens no database and sends nothing to LangSmith. The invented set makes 25 requests, since two of its postings never reach the model. A run that would make more than 30 is refused until `--calls` allows it.

**How it works.** A person labels postings from 1 to 5, and each posting is rated as the service would rate it. It passes the same search and title filters first, or neither for a posting the person pasted. Then it takes one request, with the same prompt and the same text of the posting.

**What it prints:**

- how many ratings equal the label, and how many stand within one of it, each beside what the best single score, given to every posting, would do;
- how far the ratings stand from the labels on average, and to which side;
- the good postings rated low, and the poor ones rated high;
- how often the fit, the model's same judgement out of 100, puts two postings in the order of their labels, with a rating of 1 last, as in the web app's list of leads;
- the pay and the workplace, such as remote, that the model read in the posting: how many are right, wrong or missing, and how many it made up where [your file](#a-file-of-your-own) says `"none"`;
- the postings furthest from their label, with the rating's own reason.

The pay and the workplace are marked only where the file says what the posting states, and only where the posting's source, such as a job board, does not give them in a field of its own.

A rating that was refused or failed is counted apart, never as a disagreement. So is a posting that the service would never have rated.

**What a figure is worth.** The scale has only five steps, so one score given to every posting can already look good: on the invented set, always answering 2 is within one of 18 labels of 25. Judge the first two figures by how far they stand above the count printed beside them. Judge the order of pairs against half, which is what chance gives.

A few dozen labels can show a fault, but cannot settle whether a small change helped.

### A file of your own

Keep the file outside the repository. One inside any copy of it is refused, so it cannot be committed by accident. The printed report quotes the file's titles, labels and reasons, so if you save the report, save it outside the repository too.

Copy [`invented.json`](../backend/src/job_board/evaluation/ratings/invented.json) to begin. Its labels are invented too, and measure nothing about a real person. A file holds:

| Name | What it is |
| --- | --- |
| `about` | a line of your own, printed above the figures; may be left out. The copy's says that everything in it is invented, so change it |
| `profile` | a profile, in the shape that `GET /profile` answers, with at least one target title |
| `filter_words` | the words you rule out of a title, as `{"words": ["…"]}`; may be left out |
| `postings` | the postings, each with the names below |

Each posting holds what the source gave, and what you think of it:

| Name | What it is |
| --- | --- |
| `title` | the job's title |
| `company_name` | the employer, or `board`, the name of its board, in its place |
| `location` | the place, as the posting gives it; may be `null`, never left out |
| `content_html` | the text of the posting; may be `null`, never left out |
| `label` | your own rating, from 1 to 5 |
| `workplace`, `pay_summary`, `source_level` | what the source gave in fields of its own: the workplace, the pay and the job's level, such as "Senior"; may be left out |
| `stated_workplace` | the workplace you read in the posting, to hold the rating to: `"remote"`, `"hybrid"`, `"on-site"`, or `"none"` when neither the title, the place nor the text says; left out, it is not marked |
| `stated_pay` | the yearly base pay you read in the posting, in whole US dollars, as `{"low": 180000, "high": 200000}`, or `"none"` when neither the title, the place nor the text says, or only in another currency; left out, it is not marked |
| `pasted` | `true` for a job you would add by its link, which is rated whatever its title and place |
| `why` | your reason, printed beside a rating that disagrees |
