# How the parts fit together

This page is for someone about to read the code. It says what each part of the job board is, what it hands to the next one, and what starts it. Then it says how the parts of the backend's own code [may use each other](#inside-the-backend).

```
                    Clerk, which keeps the accounts
                       ^
                       | signs a person in
                       v
 a person <------> web app <------ /api ------> service
                  (frontend/)  and the sign-in  (backend/)
                                                 ^     |
                        profiles, leads, answers |     | interview, questions,
                                                 v     v briefs, resumes
 job boards ----> fetcher ----- postings ----> database   model providers,
                 (fetcher/) <---- links ------   ^        on that person's key
                                                 |          ^
                                postings, scores |          | ratings
                                                 v          |
                                               scoring -----+
                                               (backend/)
```

The fetcher, the service and scoring do not call each other: they meet only in the database. The web app asks the service alone, but for sign-in.

## The parts

| Part | Where its code is | What it reads | What it hands on |
| --- | --- | --- | --- |
| Web app, in React | `frontend/` | what a person does, and the service's answers | requests under `/api`, with the person's sign-in where one is needed |
| Service, in Python with FastAPI | `backend/src/job_board/`, with a package for each larger feature | requests and the database | answers, rows, and requests to a model |
| Database, PostgreSQL 18 | `backend/migrations/` | | the tables that the other parts share |
| Fetcher, in Go | `fetcher/` | the job boards, which boards people's links name, and which postings somebody has a rating for, whose application forms it reads first | postings, how much writing their application forms ask for, the boards its settings name, and a row for each attempt |
| Scoring, in Python | `backend/src/job_board/scoring/` | postings, the boards the fetcher's settings name, and of each person the profile, title filters, links, marks, earlier ratings and sealed model key | scores, and which postings a person's title filters dropped |
| Clerk | none here: `tokens.py` in the service checks what it signed, without asking it | | a signed proof of who a person is |
| Model providers: Anthropic, OpenAI and Google | `backend/src/job_board/providers/` | what [each use sends](personal-data.md#what-is-sent-to-a-model) | a reply, and how much it came to |

When the job board is deployed, the service hands out the built web app too, from one address. `infra/` describes the fetcher and scoring as functions on AWS.

## What holds them together

**The tables belong to the backend.** Only its migrations, run with Alembic, make or change one. The fetcher writes postings, their forms, the boards its settings name and its own record of attempts, and refuses to run against a database that is not migrated.

**The committed description of the API** is `backend/openapi.json`, made from the service's routes. The web app's types are made from that file. A test of the backend fails when the file no longer matches the routes, and a check of the web app fails when the types no longer match the file.

**One key seals the others.** The service and scoring must hold the same `MODEL_KEY_ENCRYPTION_KEY`, or scoring cannot open the model keys that people saved.

## The path of a posting

1. The fetcher reads a board whole and stores it in one transaction, so a board is never half stored. A posting that is gone from its board is closed, and never deleted.
2. Scoring takes the open postings a person has no score for, on the boards the fetcher's settings name and those the person has a link to. Those they pasted a link to go first. The rest must fit their search, which reads titles and places, and pass their title filters.
3. A job listed on several boards is taken from one of them. The other copies then read its score.
4. The model is asked about one posting at a time. Its reply becomes a row in `scores`, and what the reply cost is counted.
5. The service reads the scores as leads. It works out a rank from how well the job fits, how new it is, its pay and its place, in the database, each time the list is asked for. A change to the weights therefore needs no new score.

`backend/src/job_board/duplicates.py` holds the rules for which boards count for a person and for one job on several boards, and `scoring/selection.py` the choice of what to rate.

## The path of a person's words

1. A resume arrives as a PDF. The service has a child process read its text, with limits on time and memory, then stores the text in the database. The file itself is not kept.
2. The person corrects that text and saves it. Only text they have checked goes to a model.
3. The interviewer reads the checked resume, the profile and why the person passed on their latest jobs, and asks one question at a time. It saves what it learns into the profile, a section at a time, under the same rules as the forms on the page.
4. Scoring reads the profile, and never the resume. Questions about leads read the profile too, and not the resume. Briefs and tailored resumes read the checked text.
5. What is kept stays in the database until the person replaces or deletes it. [Personal data](personal-data.md) says what is kept, what is sent, and what a deletion does not reach.

## What runs when

| What | When | Where |
| --- | --- | --- |
| The service | always | one process, which also serves the pages when deployed |
| An interview's turn, a question, a brief, a tailored resume | when a person asks | a task of the service, which goes on after the route has answered; the page asks again until it is done |
| The migrations | before each deploy of the service | in the new image, while the old version still serves |
| The fetcher | once a day when deployed, and by hand elsewhere | one run, which reads every board and exits |
| Scoring | every fifteen minutes when deployed, for each person with postings left whose profile has not changed for half an hour, and by hand elsewhere | one batch of at most 25 postings for each person |

On AWS, a small function finds who has postings left and a profile that has not just changed, and puts one message for each in a queue. The scoring function takes one person from it at a time, with at most two running at once. [The scheduled functions](../infra/README.md) has their picture, their costs and their alarms.

Run by hand, `python -m job_board.scoring` goes through everyone with postings left in turn, however new their profile, and exits. Both ways use the same batch, `scoring/batch.py`, and one person never has two at once.

## Inside the backend

In this section a part is a package, or a module on its own, directly under `backend/src/job_board/`. Two rules say how these parts may use each other, so that you can read one, and change it, knowing only the few that it rests on.

Not all of the code keeps them yet. A test holds each rule, and lists under `STILL_TO_GO` what breaks it today. Anything new that breaks it fails the test. So does a line of the list that is no longer true, so the list only gets shorter.

### Which part may import which

- **Shared code comes first.** It is what several features need, and it knows none of them. Its parts stand in an order, and each imports only parts that stand before it.
- **Features stand beside each other**, such as `briefs`, `interview` and `scoring`. A feature may import any shared code. It imports another feature only for a reason that the test gives, and never in a circle. Anything else that two features need is shared code.
- **The web is in front.** A web file answers requests, so it imports FastAPI. It belongs to a feature or to shared code, and imports what that may. It also imports the web files that every route shares, such as `people.py`, which themselves import only the ground, the first group below. Only a web file imports a web file, so that what a part does can be used without a request, as the scheduled functions use `scoring`. Only `app.py` imports a file that makes a router.
- **The starts are on top**: `app.py`, the commands, the scheduled functions, the evaluation and a few modules that are run by name. Routers aside, they may import anything, and only a start imports one.

Shared code has four groups. These are their parts, from the first to the last:

| Group | Parts |
| --- | --- |
| the ground: settings, the database and its tables, and rules for text | `table_codes`, `writing_kinds`, `unseen_characters`, `plain_words`, `prompt_data`, `model_words`, `profile_rules`, `published_lengths`, `company_names`, `settings`, `logging_setup`, `process_memory`, `database`, `models` |
| the model providers and the key | `providers`, `environment_refusal`, `model_key`, `model_errors` |
| what the service is about | `titles`, `duplicates`, `profile_sections`, `profiles`, `resumes`, `searches` |
| asking a model | `tool_calls`, `run_failures`, `on_request`, `model_runs`, `usage`, `writings`, `writing_state`, `listed_writings` |

`backend/tests/test_who_imports_whom.py` holds this rule. It names every part in one of its lists, and for each shared part the ones it imports, so that a new import between two of them is added there on purpose.

### Which part may use which table

Each table has one owner: the part that writes it, and that answers what others ask about it. Another part asks the owner, by calling a function of its, or by joining on a condition that it offers. A part whose statement has to join the tables of several owners, as the list of leads does, may read them itself, and the test names it with the reason. One statement is never made into one for each lead to keep this rule.

A route names `Person` as the type of who is signed in, and that is no use of the table.

`backend/tests/test_who_reads_which_table.py` holds this rule and names each table's owner. It goes by the names a module takes from `models.py`, so it does not tell reading from writing. Nor does it see the fetcher, which is in Go and writes `Posting`, `PostingForm`, `SettingsBoard` and `FetchRun`: the owner of those answers for them in the backend.

## Where to read next

- [The backend](../backend/README.md), [the fetcher](../fetcher/README.md), [the web app](../frontend/README.md) and [the scheduled functions](../infra/README.md) each have a page of their own.
- [Design choices](design-choices.md) says why the parts are as they are.
- [Changing the code](changing-the-code.md) gives the rules each package of the backend holds to, and every place to touch when you add something.
