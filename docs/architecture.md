# How the parts fit together

This page is for someone about to read the code. It says what each part of the job board is, what it hands to the next one, and what starts it. Then it says how the parts of the backend's own code [may use each other](#inside-the-backend). [The glossary](glossary.md) has the words that mean something of their own here, such as lead, board and writing.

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

While they run, the fetcher, the service and scoring do not call each other: they meet only in the database. The web app asks the service alone, but for sign-in.

## The parts

| Part | Where its code is | What it reads | What it hands on |
| --- | --- | --- | --- |
| Web app, in React | `frontend/` | what a person does, and the service's answers | requests under `/api`, with the person's sign-in where one is needed |
| Service, in Python with FastAPI | `backend/src/job_board/`, with a package for each larger feature | requests and the database | answers, rows, and requests to a model |
| Database, PostgreSQL 18 | `backend/migrations/` | | the tables that the other parts share |
| Fetcher, in Go | `fetcher/` | the job boards; which boards hold a job whose link a person pasted; and which postings somebody has a rating for, since it reads the application forms of those first | postings, how much writing their application forms ask for, the boards its settings name, and a row for each attempt to read a board |
| Scoring, in Python | `backend/src/job_board/scoring/` | postings, the boards the fetcher's settings name, and of each person: the profile, the words they ruled out of titles, the links they pasted, the jobs they applied to or passed on, the earlier ratings and the sealed model key | scores, and which postings a person's title filters dropped |
| Clerk | none here: `web/session_tokens.py` in the service checks what it signed, without asking it | | a signed proof of who a person is |
| Model providers: Anthropic, OpenAI and Google | `backend/src/job_board/providers/` | what [each use sends](personal-data.md#what-is-sent-to-a-model) | a reply, and how many tokens it took |

When the job board is deployed, the service hands out the built web app too, from one address. `infra/` describes the fetcher and scoring as functions on AWS.

## What holds them together

**The tables belong to the backend.** Only its migrations, run with Alembic, make or change one. The fetcher writes postings, their forms, the boards its settings name and its own record of attempts, and refuses to run against a database that is not migrated. The service writes postings too: the jobs that people add themselves.

**The committed description of the API** is `backend/openapi.json`, made from the service's routes. The web app's types are made from that file. A test of the backend fails when the file no longer matches the routes, and a check of the web app fails when the types no longer match the file.

**One key seals the others.** The service and scoring must hold the same `MODEL_KEY_ENCRYPTION_KEY`, or scoring cannot open the model keys that people saved.

## The path of a posting

1. The fetcher reads a board whole and stores it in one transaction, so a board is never half stored. A posting that is gone from its board is closed, and never deleted. A job that a person adds comes in through the service, into the same table, and is theirs alone.
2. Scoring takes the open postings a person has no score for, on the boards the fetcher's settings name and those the person has a link to, and the jobs that they added. Those they asked for, by a link or by adding them, go first. The rest must fit their search, which reads titles and places, and pass their title filters.
3. A job listed on several boards is taken from one of them. The other copies then read its score.
4. The model is asked about one posting at a time. Its reply becomes a row in `scores`, and what the reply cost is counted.
5. The service reads the scores as leads, and beside them the jobs that the person added and that have none yet. It works out a rank from how well the job fits, how new it is, its pay and its place, in the database, each time the list is asked for. A change to the weights therefore needs no new score.

In `backend/src/job_board/`, `postings/duplicates.py` holds the rules for which postings count for a person and for one job on several boards. `title_filters/search_and_checks.py` puts postings to a person's search and title filters, and `scoring/selection.py` asks both when it chooses what to rate.

## The path of a person's words

1. A resume arrives as a PDF. The service has a child process read its text, with limits on time and memory, then stores the text in the database. The file itself is not kept.
2. The person corrects that text and saves it. Only text they have checked goes to a model.
3. The interviewer reads the checked resume, the profile and why the person passed on their latest jobs, and asks one question at a time. It saves what it learns into the profile, a section at a time, under the same rules as a section that the person saves in the web app.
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

On AWS, a small function finds who has postings left and a profile that has not just changed, and puts one message for each in a queue. The scoring function takes one person from it at a time, with at most two running at once. [The scheduled functions](../infra/README.md) has their picture and their alarms.

Run by hand, `python -m job_board.scoring` goes through everyone with postings left in turn, however new their profile, and exits. Both ways use the same batch, `scoring/batch.py`, and one person never has two at once.

## Inside the backend

In this section a part is a package, or a module on its own, directly under `backend/src/job_board/`. `scoring` is one, though it also runs by itself. Two rules say how these parts may use each other: [which part may import which](#which-part-may-import-which), and [which part may use which table](#which-part-may-use-which-table). So you can read one part knowing only the few that it rests on.

All of the code keeps both rules. A test holds each, and fails when something new breaks it.

### Which part may import which

The code is of four kinds:

- **Features** stand beside each other, such as `briefs`, `interview` and `scoring`. A feature may import any shared code that is not a web file. It imports another feature only for a reason that `test_who_imports_whom.py` gives, and never in a circle. Anything else that two features need is shared code.
- **Shared code** is what several features need, and it imports none of them. Its parts stand in an order, and each imports only parts that stand before it. The order has four groups:
  1. the ground: settings, the database and its tables, a person's own row, and rules for text
  2. the model providers and each person's key
  3. what the service is about, such as which postings are one job
  4. what asking a model takes, such as counting what was used
- **Web files** answer requests. They are kept apart so that what a part does can be used without a request, as the scheduled functions use `scoring`.
  - A web file is one that imports FastAPI, or Starlette, on which FastAPI is built. Every file of `web` is one too: that part holds what the routes of several features share, such as who is signed in.
  - The files of `web` import only the ground and each other. Any other web file belongs to a feature or to shared code, and imports what that may, and `web` as well.
  - Only another web file or a start, the last of these kinds, imports a web file. Only `app.py` imports one that makes a router.
- **Starts** are where something begins. The web server is told to load `app.py`, or `pages.py` and `unread_answers.py` when deployed. The commands, the scheduled functions, the evaluation and `openapi_description.py` are run by themselves. Routers aside, they may import anything, and only a start imports another start.

A package's `__init__.py` says what the package is for, and imports nothing: Python runs it with every module of the package, so whatever it imported would be loaded with each of them.

`profiles` is shared code, so any feature may import it, though not its routes. `leads` is a feature that two others build on: `marks` shows a marked job as a lead is shown, and `questions` finds leads as the page does. So `leads` can import neither of them. One route, `/leads/{posting_id}/standing`, says whether a lead is marked or starred now. It needs the lead's mark, so it belongs to `marks`, though its address begins with `/leads/`.

`backend/tests/whole/test_who_imports_whom.py` holds this rule. Its lists name every part and, for each shared one, the parts it imports, so that a new import between two of them is added there on purpose.

### Which part may use which table

Each table has one owner, which answers what others ask about it. That is the part that writes it or, for the four tables that the fetcher writes (`Posting`, `PostingForm`, `SettingsBoard` and `FetchRun`), a part of the backend that answers for it.

Another part asks the owner, by calling one of its functions, or by joining on a condition that it offers. A part whose statement has to join the tables of several owners, as the list of leads does, may read them itself, and `test_who_reads_which_table.py` names it with the reason. One shared part, `postings`, reads the tables of several features for all the others, to say which postings a rating, a mark or a writing covers. Never replace one statement with one for each lead in order to keep this rule.

Of the four that the fetcher writes, `Posting` alone is written by its owner too, for the jobs that people add. The table of people, `Person`, is not written by its owner, the module `person_row`: `web` adds a person's row as they first sign in, and `deletion` removes it. `person_row` locks the row for a change that the person's other changes must wait for, and says whether the row is still there. Naming `Person` only as the type of the signed-in person does not count as using the table.

`backend/tests/whole/test_who_reads_which_table.py` holds this rule, and names each table's owner. It does not tell reading from writing, and it does not see the fetcher.

## Where to read next

- [The backend](../backend/README.md), [the fetcher](../fetcher/README.md), [the web app](../frontend/README.md) and [the scheduled functions](../infra/README.md) each have a page of their own.
- [Design choices](design-choices.md) says why the parts are as they are.
- [Changing the code](changing-the-code.md) gives the rules each package of the backend holds to, and every place to touch when you add something.
