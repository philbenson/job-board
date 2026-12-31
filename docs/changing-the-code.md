# Changing the code

This page is for whoever is about to change the job board's code. It gives the rules each package of the backend holds to, [where a new module goes](#where-a-new-module-goes), [what a comment is for](#writing-a-comment), then every place to touch when you add something, and what happens if one is forgotten. Some of these have no test behind them, and the page says which.

A path begins at `backend/src/job_board/`, or at `backend/` when it begins with `tests/`. A path into another part begins with that part's name, and a bare file name is in the package that its paragraph is about. A test is given by its file name alone, and no two have the same one. `tests/` has a folder for each package but `model_runs`, which is tested through what uses it, in the folders of `briefs`, `interview`, `questions` and `tailoring`. `tests/whole/` is for what several packages, or all of the code, must hold, and `tests/each_program/` for what every Python program that a test starts loads first. The test of a module that is in no package is directly in `tests/`, with what the tests share. [The packages](../backend/README.md#the-packages) says what each one is for, and [how the parts fit together](architecture.md) comes first if the project is new to you.

Before your first commit, turn on [the git hooks](../tools/README.md#the-git-hooks), once in each clone, from the repository root: `sh tools/install-hooks.sh`. They refuse a commit that holds a private name, a personal email address or a phone number, and a push of commits made under such an address. Without them, the check runs only on GitHub, when the commit is already public.

You are adding: [a model provider](#adding-a-model-provider) · [a kind of writing](#adding-a-kind-of-writing-about-a-job) · [a table or a column, a route that writes, or a panel](#adding-a-table-or-a-column-that-holds-something-of-a-person) · [a section of the profile](#adding-a-section-of-the-profile) · [a source of postings](#adding-a-source-of-postings) · [a form of address](#adding-a-form-of-address) · [a title family or a place](#adding-a-title-family-or-a-place) · [a language or a framework](#a-language-or-a-framework) · [a purpose of usage](#adding-a-purpose-of-usage) · [a kind of drop](#adding-a-kind-of-drop) · [a limit the web app says too](#adding-a-limit-the-web-app-says-too) · [a refusal the web app tells apart](#adding-a-refusal-the-web-app-tells-apart)

## Before you change a package

Each package holds to a few rules, and some have no test behind them.

**`questions`.** A model answers a person's question about their leads, with tools that look things up for it. A posting may hold instructions meant for the model. So a tool only reads, inside `reading(...)`, whose transaction refuses a write, and it takes neither a person's number nor anything like a query. It gives what it finds through `found_block`. What a person writes beside a job, in a note, a reason for passing or an update, goes through `given_words` in `text/addresses_left_out.py` first, which takes out the web addresses that begin with `https://` or `www.`. `given_note.py` does this for a note, and leaves out its fields for an address. A new tool is added to the test of its fields in `test_question_tools.py`, and to the test of a model that obeys a posting in `test_question_runs.py`. No address a model writes becomes a link: an answer names a lead by its number, and only one that a tool of that run gave, or the job the question is about. A question gets at most six model calls.

**`briefs`.** One request, with no tools. A fit is something the job asks for that the person has. It rests on words of the resume, or of the skills in the profile, and `copied_words.py` looks for them there. The model is sent the whole profile. `skill_lines` in that file picks the part of it that a fit may rest on, so no fit rests on a new section until it is added there and in the instructions in `prompt.py`.

**`tailoring`.** It may add nothing. `added_facts.py` holds each line the model writes to the lines it says it came from, and refuses when in doubt, but for three cases let by on purpose, which its opening names. In place of a refused line, `tailored_resume.py` puts the person's own words, and it counts the refused ones. To change that check, first add lines to `tests/invented_rewordings.txt`, those it should refuse as well as those it should let stand. Never loosen it to pass one honest line without looking for the made-up line that would pass with it.

**`interview`.** This is the one model with tools that write, and it is given the titles and companies of jobs passed on, which are other people's words. So a save, and the end of the interview, are refused until the person has answered once (`_tools` in `graph.py`), and a new tool that writes goes behind the same check. The titles stay in the conversation after that, so the check is a partial one. A turn runs as a task of the service, after the route has answered: tests wait for it with `ModelRuns.settle()` and script the model with `tests/scripted_model.py`. The interviewer's steps are kept in the tables of LangGraph's PostgreSQL saver, the library's own store. The migrations make those tables, and the service never calls the saver's `setup()`. `test_checkpoint_tables.py` fails when an upgrade would build them differently, so a new version of the saver needs its migration first.

**`marks`.** The interviewer is told the latest jobs passed on with a reason (`passes.py`), as data between `<passed>` tags. Each reason goes through `given_words` in `text/addresses_left_out.py` first, which takes out the web addresses that begin with `https://` or `www.`. So does whatever else a model is given of a reason, an update or a note. `order.py` says once in what order the marks come. Which day a mark or an update may have is said in `text/days.py`, for every day that a person gives. The stages of an application are named by `Stage` in `table_codes.py`, and in `frontend/src/api/applicationUpdates.ts`. The table `application_updates` has a check made from `Stage`, so a new stage needs a migration.

**`job_notes`.** One Pydantic class, `JobNote` in `note.py`, checks a note as it is written and as it is read. So a rule that is tightened needs the stored notes migrated first. Which note answers for a job is said in `postings/duplicates.py`. A document that the person brought is checked by `DocumentToWrite` in `document.py` as it is written, and never again. A note is given to the model of a question alone, and a document to none, which `test_what_a_provider_is_sent.py` holds.

**`resumes`.** The text is read by `python -I -m job_board.resumes.text_child`, which the service starts with an empty environment and limits on processor time and memory. The file is held in memory and never kept. So that uploads cannot fill the memory, only a few are taken at once, and each gets its place from `ResumeTextReader.place` before a byte of it is read.

**`postings`.** A query that picks postings to rate or show goes through `duplicates.py`. It leaves out the boards that only other people's links name and the jobs that other people added (`counts_for`), and gives a job on several boards once. A job that the person added is left out while a board lists it too (`_giving_way`), so the two are never compared. The added job is rated all the same while the board's posting cannot be: the model's reply about that posting could not be read, or a request about it failed and it [waits a day](../backend/README.md#scoring-by-hand). The board's posting then shows that rating. Only `own.py` writes a job that a person added. It refuses them a second with the same company, title and place, the words that make two postings one job.

What reads one posting by its id does not ask whether its board counts. It goes by what the person already has on the posting, such as a rating or a link. A job that they added gives them a board's posting with the same words only if that board counts for them, and the posting was open on the day they added the job, or later. The same words are not enough, since the person chose them. A posting can also belong to one person, and to anybody else its id is one that does not exist. So an id that a request or a model gave is looked up through `theirs_to_act_on` or `job_key_of`, which both ask whose it is. Two tests in `tests/whole/` watch over that:

- `test_requests_that_name_a_posting.py` tries each request that the API describes as taking a posting's id, a new one too, and fails when it cannot send one. It misses a route left out of the description, and a request that comes to a posting another way, such as by words or from the id of a document.
- `test_who_reads_which_table.py` fails for a new module that uses the table `postings`, until somebody has seen whose postings the module takes and added it to `USES_POSTINGS`.

Neither notices a new read in a module that is on that list, or one that goes through another module's function, such as in a new tool of the questions.

`select_batch` in `scoring/selection.py` chooses what to rate in three steps, whose order must hold:

1. **The postings left to rate**, with those the person asked for set apart (`left_to_rate.py`). A person asks for a posting by pasting its link, or by adding a job with its text. Of a job added so, one posting alone is set apart, and only until the job has a rating. The postings set apart skip the next step, so they are in no count or record of what it leaves out.
2. **The search, then the checks** (`title_filters/search_and_checks.py`).
3. **One board for each job** (`one_board_each` in `duplicates.py`). A posting is dropped before this step, never after it, or it would hold back its copies on other boards.

`duplicates.py` also says once which postings a mark, a star, a note, a document or a writing covers (`marks_of_job`, `stars_of_job`, `notes_of_job`, `documents_of_job`, `writings_of_job`). Marking a job leaves its star, and `leads/search_request.py` puts starred leads first in each order, so an undone mark brings the lead back starred.

`leads_of`, there too, says what a person's leads are, and `closed_leads_of` which of their jobs have closed. A job is in one of the two at most, and what orders and finds the leads takes either. **A lead can have no score**, since a job that they added is one before it is rated. What orders or compares by the score then takes `SCORE_OR_OWN_FIT` in `leads/rank.py`: the score, or without one the fit that the person noted themselves. What orders by it must also say where a job with neither goes, since PostgreSQL puts a missing value first when it sorts from high to low.

**`evaluation`.** Tracing sends each request to a model, and the reply, to [LangSmith](measuring.md#what-langsmith-gets), an outside service. The evaluation alone may turn it on, since it makes and drops a database of its own and reads no table of yours. The ratings may be measured on a real person's file, so that part turns tracing off around its calls, and sends LangSmith nothing. What the evaluation sends a model comes from the service's own functions, never a copy, and `test_ratings_as_the_service.py` fails when its request for a rating is not the service's. `marking.py`, `report.py`, `data_set.py` and `experiment.py` know nothing of interviews, so that another part can be measured with them. `test_evaluation_apart.py` fails when loading one of them loads a module of the interview, or another module of `evaluation`.

## Where a new module goes

This is about the backend. For the web app, read [where a component goes](../frontend/README.md#where-a-component-goes).

A new module goes in the part of the backend whose job it does. [Inside the backend](architecture.md#inside-the-backend) says how the parts may use each other. Two tests hold that: `test_who_imports_whom.py` and `test_who_reads_which_table.py`.

- **What answers a request** goes in a file of its own, such as `routes.py`, and what the request does in another. Then other code can import the second.
- **What the routes of several features share** goes in `web`, if it needs only [the ground](architecture.md#which-part-may-import-which). What knows more, such as how a run is refused, goes in a file of its own in the shared part it is about, as `model_runs/refusals.py` does.
- **What works on plain text**, whatever it is about, goes in `text`. Its `__init__.py`, and that of `web`, say what belongs there.
- **What reads a person's or a posting's text with a pattern or a `while`**, in whatever package, gets a row in `backend/tests/whole/test_long_runs.py`. That test times it on long texts, and fails until the function has a row there or a reason to have none. It does not notice a function that reads by a `for` alone.
- **What two features need** goes in shared code. If one feature really builds on another, add the two to `TIES` in `test_who_imports_whom.py`: first the one that imports, then the one it imports, with a reason that explains it to a newcomer.
- **A new package, or a new module directly under `job_board/`**, goes in a list of `test_who_imports_whom.py`, which fails until it does:
  - `FEATURES` for a feature
  - `SHARED` for shared code, after every part that it imports
  - `STARTS` for what is run by itself
- **A new table** gets an owner in `OWNERS` in `test_who_reads_which_table.py`, which fails until it has one.
- **A list of codes that a table's check is made from** goes in `table_codes.py`, since the tables import it, and each change to it needs a migration.

When one of the two tests fails, its message names the file, what it uses, and what to do. Move the code before you think of adding to a list. When the message says that a line is out of date, delete it in the same commit.

## Writing a comment

A comment is for the next person to change the code beside it. It gives what the code cannot show: a reason, a limit, or what a caller can rely on. No test notices a false one, so these rules hold in every part of the repository:

- **A module opens with what it promises.** A list of what is in it, or of what uses it, goes out of date.
- **A fact from outside says when it was read**, such as a provider's limit or a host's rule. One about a library can name the version instead.
- **Another place is named by its path and symbol**, never by a line number. What that place does is said there, not here.
- **A comment claims no more than the code does.** One on a check says what gets past it, where a reader would think nothing does. One on a test claims only what the test asserts.
- **A changed fact changes every comment that states it**, in the same commit. Search for the old name, number or list first.

Two kinds of docstring are read outside the code. That of a route, or of the body of a request or an answer, is published in the API description, so [that file is written again](../backend/README.md#the-api-description), and the types with it. That of what a model fills in is sent to the model, whether it is the input of a tool, such as a section of the profile, or a set form, such as a rating. Change it as you would a prompt.

## Adding a model provider

A person's provider is read from their key's own row, never from a constant. The rest of the service holds a `Provider` and asks it, so a new one is written in these places:

1. **Its module**, `providers/<name>.py`: client, address, model, prices, failures and refused settings. Import its library inside the functions that need it, never at the top, since every process imports every module and pays for it in memory. What cannot be written without the library goes in a second module, as `anthropic_chat.py` does. If its model is dearer than the others, read again the reasons in `limits.py` of `briefs/`, `questions/` and `tailoring/`, which argue each daily limit from what the dearest costs.
2. **Its name**: a line in `providers/named.py`, and its code in `ProviderCode` in `table_codes.py`, with a migration, since the table of model keys has a check made from it. `test_providers.py` compares the two lists.
3. **Its library's name** in `CLIENTS` in `test_provider_seam.py`, which fails until it is there. The same file fails when a module outside `providers/` imports a provider's library, or one provider's own module, which only `evaluation/settings.py` may.
4. **Its canned answers**: a module like `tests/canned_openai.py`, named in `tests/canned_providers.py`. That puts it through every test the others pass.
5. **Its requests on record**, in `tests/what_<code>_is_sent.json`. From `backend/`, `WRITE_WHAT_IS_SENT=1 uv run pytest -n 0 tests/whole/test_what_a_provider_is_sent.py` writes the file, to be read in the diff.
6. **A failure no other provider has**, if there is one: in `RunFailure` in `table_codes.py`, with a migration, since three tables' checks are made from it, and in the web app's sentences in `frontend/src/components/wording/modelFailures.ts`, which the type check asks for. Two more lists in `table_codes.py`, `KeyFailure` and `ScoringStop`, are about the person's key. The table of model keys has a check made from each, so a failure added to either needs the migration to change that check too. Such a failure also has its code in `frontend/src/api/modelKey.ts`, which the type check asks for, and a sentence in `frontend/src/components/modelKey/`. Nothing notices a failure that belongs in one of these three places and was left out:
   - `KeyFailure`, if the key itself no longer works. The provider's module returns it beside the reason, and nothing more is asked on that key. Its sentence is in `modelKeyWords.ts`, and the type check asks for that too.
   - `ScoringStop`, if the key still works, but the failure stops the scoring and the key's owner can put it right. The reason goes in the docstring of `model_key/scoring_stop.py`, and the sentence in `ScoringStopped.tsx`, where nothing notices when it is missing.
   - `scoring/failed_ratings.py`, if it may be one posting's alone, or if the request cost nothing. One that the file does not know stops the person's batch and counts toward their daily limit.
7. **The files to write again by their commands**: the [API description](../backend/README.md#the-api-description), which a test compares with the app, and the web app's types, which are made from it.
8. **The web app**: its code in `frontend/src/api/modelProviders.ts`, and its steps for getting a key in a file beside `frontend/src/components/modelKey/KeySetup.tsx`. With the new types, the type check asks for both. Its name, addresses and costs come from the service.
9. **The pages that name the companies**: `docs/personal-data.md` first, since it says where a person's words go. From the repository root, `git grep -i openai -- '*.md' render.yaml` finds the rest, with the memory figures in `render.yaml`, which are measured with every client loaded. It does not find [Design choices](design-choices.md#models-and-keys), which says how many companies there are and names none. Nothing notices when one is missing.

These rules hold for every provider:

- Ask for a model inside `async with provider.opened(...)`, or have whoever opened it close it, since not every client closes its connections.
- A reply that goes back to the model later is marked with its key by `noted` and sent by `provider.history`. Another provider or key may have written it, and it may hold a tool call that was never answered, which OpenAI refuses.
- A test gives the service a stand-in model. Without one it would ask the real company, so [the tests' guard](../backend/README.md#testing-it) refuses the connection and fails the test.
- A change to anything sent to a provider fails `test_what_a_provider_is_sent.py`. If you meant it, write the file again as in step 5.
- Read each upgrade of a client for new settings of the environment, by [the rule on refused settings](../backend/README.md#settings-the-service-refuses). Each provider's tests check that those its client is known to read, and the service does not refuse, change nothing of a request. Nothing notices one that an upgrade adds.

## Adding a kind of writing about a job

A brief is one kind, a tailored resume the other.

Write the new kind's name first, run the backend's tests, and keep what they print. For each file that names the other kinds, `test_pages_name_each_kind.py` gives the lines to read. One mention is enough for that test, so once a file has the new kind anywhere, it says no more about the file's other sentences.

1. **Its name** in `WritingKind` in `table_codes.py`, with a migration, since the table of writings has a check made from it. If the pages use the name for something else too, as they do "resume", give it another word to be looked for by, in `WORDS` in that test.
2. **Its package**, with a `Writing` that holds its limits, as `briefs/asking.py` does, its run, and its routes, included in `app.py`.
3. **Whether a job has one**, which the lists of the leads and of the marked jobs say: its line in `STALE_AFTER` in `leads/listed_writings.py`, and its field in `ListedLead` and in `Mark`.
4. **[Its purpose of usage](#adding-a-purpose-of-usage)**, with what it is likely to cost and how many a day may have.
5. **Its lines in the test of [who imports whom](#where-a-new-module-goes)**: the package in `FEATURES`, and in `TIES` that `leads` and `provider_choice` import it.
6. **The web app**, once the types are written again: its requests in `frontend/src/api/`, and its panel in `frontend/src/components/writings/`, where `LeadWritings.tsx` and `useLeadWritings.ts` name each kind.
7. **The sentences that name each kind**, at the lines that the first run gave, and a row for its package in [the backend's page](../backend/README.md#the-packages).

A test or the type check fails while any of those is missing. Nothing notices these:

| Where | What |
| --- | --- |
| a file that names the kinds in several sentences | every sentence but the first that names the new kind, which is enough for the test. In `frontend/src/components/modelKey/KeyStepParts.tsx`, for one, once `KeyCosts` names the kind, nothing notices that the sentence in `WhatALimitStops` leaves it out |
| [what an obeyed posting can do](design-choices.md#what-an-obeyed-posting-can-do) | a row for the new kind in the table there, which says what a posting could make the model do. Under that table, "the other three" counts the requests that have no tools |
| `paths` in `.github/workflows/backend.yml` | the pages and the components that `test_pages_name_each_kind.py` reads. It fails for a file that names two kinds and leaves another out, which no page can do until there is a third |
| `test_writes_after_deletion.py` and `test_google.py` | its request, in `FOUND_GONE` of the first and among the models that the second asks |
| the tests of the package and of the panel | the new kind's own cases |

What was written is kept, and read back through the Pydantic class it has today. So a new field takes a default, or a migration writes it into every one kept.

## Adding a table or a column that holds something of a person

This is also for a new route that writes (step 4) and a new panel for signed-in people (step 5).

A deletion, by `DELETE /me` or by `python -m job_board.deletion`, takes the person's row, and every other row of theirs goes with it. So a new one has to hang on that row.

1. **The table**, with its migration and [its owner](#where-a-new-module-goes), references `people`, or a table that does, with `ON DELETE CASCADE`. A new column goes in such a table, never in a shared one. One shared table also holds rows that belong to one person: a posting of the source `own` names its owner in `person_id`, and goes with them. That is for a job of theirs, which everything about a job then works on, and for nothing else. What a person has on any posting still goes in a table of its own. Its key to `postings` cascades too, or the table is named in `HOLD_A_JOB_BACK` in `postings/own.py`, which empties it for a job that is removed: a test fails until one or the other is done. A migration runs while the older version still serves, and the scheduled functions are deployed apart. Add first; remove, rename or make required in a later change: [after the first deploy](deploying.md#after-the-first-deploy).
2. **A row for it** in `PLANTS` in `tests/planted_everywhere.py`. A table or column that says nothing of anyone is named in `SHARED` in `test_deletion_reach.py` instead. The tests fail until one or the other is done. `OWNED_ROW_BY_ROW`, beside it, is for `postings` alone.
3. **Anything kept outside the database**, such as a file, is deleted by name in `deletion/removal.py`. Nothing there is today, and nothing notices when it is missing.
4. **A new route that writes** can find the person gone, and answers 409. `web/writes_after_deletion.py` adds that to the description of each `PUT` and `POST` of a signed-in person. A route that saves nothing new is named there, and one with a 409 of its own says this reason too.
5. **A new panel for signed-in people** has [a folder named like its client](../frontend/README.md#where-a-component-goes), listed in `PANELS` in `frontend/src/components/folders.test.ts`, which fails until it is. The panel goes in `Panels` in `frontend/src/components/account/Account.tsx`, and in the comment above it, which names every panel. `Panels` leaves the page as soon as a deletion is asked for, since any later request would make the person's row anew. Give it a heading and an address in `frontend/src/components/panel/pageParts.ts`, which the links at the top of the page are made from. Put it inside a `PanelBoundary` with that part, so that an error in it leaves the other panels on the page, and add it to `Account.boundaries.test.tsx`, beside `Account.tsx`. Nothing notices a panel with no boundary. Where a change in it moves the leads, or changes what another list shows, pass a count of its changes to each of those lists in `Account.tsx`. Nothing notices a list that is not told.
6. **Two lists tell people what is kept.** Name the new thing in the one in `frontend/src/components/account/DeleteMyDataPanel.tsx`, which says what a deletion takes, and in the table of [Personal data](personal-data.md#what-is-kept-and-where). Nothing notices when either is missing.

Work under way when a person goes ends quietly. An interview's run [holds a claim](design-choices.md#models-and-keys) in the interview's row, which goes with the person, so the run ends as if another had taken the claim over. The batch being rated for the person ends as `person gone`. Neither is a failure.

## Adding a section of the profile

1. **Its body** in `profiles/sections.py`, with [its limits](#adding-a-limit-the-web-app-says-too). The interviewer's model reads the descriptions of its fields too.
2. **Its field** in `profiles/profile.py`, and **its route** in `profiles/routes.py`. The field is null until the section is saved, and the table needs no migration.
3. **The interviewer's tool that saves it**, in `SectionName` and `SECTION_TOOLS` in `interview/tools.py`.
4. **Its lines** in `profiles/profile_text.py`. A rating reads that text alone.
5. **Its longest text**, in `LONGEST_PROFILE_CHARACTERS` in `provider_choice/cost_estimates.py`.
6. **An answer that gives it**, and what should be saved from that answer, for the made-up engineer in `evaluation/people/back_end_engineer.py`, who answers every section. Until somebody gives it, no measured interview shows whether it is saved right.
7. **The number of sections**, in `INSTRUCTIONS` in `interview/prompt.py` and in [what the job board does](what-it-does.md#the-profile), whose table gets a row for it.
8. **The files to write again by their commands**: the [API description](../backend/README.md#the-api-description) with the types made from it, and [what each provider is sent](#adding-a-model-provider) (step 5 there).
9. **The web app**, once the types are written: its reading in `frontend/src/api/profile.ts`, its heading in `frontend/src/components/wording/sectionHeadings.ts`, and its part in `frontend/src/components/profile/ProfilePanel.tsx`.

A test or the type check fails while any of those is missing. Nothing notices these:

| Where | What |
| --- | --- |
| `INSTRUCTIONS` in `interview/prompt.py` | what the section holds, in the list that follows the number of sections |
| `INTERVIEW_MODEL_CALLS` in `interview/graph.py` | whether the requests an interview may make are still enough with one more section |
| `scoring/prompt.py` | what a rating should make of the section |
| the description of `read_profile` in `questions/tools.py` | the list of what the profile holds |
| `skill_lines` in `briefs/copied_words.py`, with `briefs/prompt.py` | whether a brief's fits may rest on it. It stays out until both name it |
| `FREE_TEXT` in `evaluation/profile_fields.py` | its fields that hold a sentence of the person's own. Any other field is marked by its exact words |
| `test_profile_sections.py`, and `profile.test.ts` and `ProfileParts.test.tsx` in the web app | the new section's own cases: its limits, what is folded in it, its save and its form |

A stored profile is read through today's rules, and one value they refuse makes the whole of it unreadable. So a tighter limit needs the stored profiles migrated first. A higher limit, or a new choice in a list, ships in two steps, a version that reads it and then one that lets it be saved. If it ships in one, do not go back to a version before it.

## Adding a source of postings

| Where | What | If you forget |
| --- | --- | --- |
| a package of its own in `fetcher/internal/`, as `lever/` is | its name, the public address it is asked at, and the reading of its answers, with its reader of application forms if it publishes them. A source whose forms are read must also give the time each posting last changed (`SourceUpdatedAt`) | there is nothing to read it with; without that time, a form that failed once is never asked for again, and nothing notices |
| `fetcher/internal/sources/sources.go` | the source, and whether its feed lists every open job or only the newest (`Lists`) | it is never read |
| `fetcher/internal/settings/settings.go` | its setting, its place in the check that at least one source is named, with the message, and whether the source finds a board in any letter case, which `links/addresses.py` says too | it is never read, or a fetcher that reads it alone does not start; with the wrong letter case, a board is not found, or is read twice, and nothing notices |
| `_LISTS_OTHERS_JOBS` in `postings/duplicates.py`, if it lists other employers' jobs | that the employer's own posting goes first. It holds one name today: for a second, make it a set, and change both `_place` and `_place_of`, which must give one order | nothing notices |
| `frontend/src/components/job/SourceCredit.tsx`, if it asks to be credited | its name and link beside each job. It knows one source today | nothing notices |
| `infra/app/variables.tf`, `every_list` in `infra/app/functions.tf`, and a `TF_VAR_` line in the step of `.github/workflows/deploy-aws.yml` that plans | its setting, for the scheduled fetcher. A list that names companies is `sensitive` and comes from a repository secret, or the public log shows it; any other comes from a variable | the deployed fetcher never reads it. Once it is in `every_list`, tests ask for the other places |
| `A_LIST_IS_SET` in `deploy-aws.yml` | that naming this source alone is enough to deploy | a test compares it, and the fetcher's own check, with `every_list` |
| `infra/app/tests/app.tftest.hcl` | its setting, in the values and the map of `every_list_reaches_the_fetcher`, in the map of `the_names_of_companies_stay_out_of_the_workflow_log`, and in the text of `A_LIST_IS_SET` that this run and `jobicy_alone_is_enough_for_the_fetcher_to_read` expect. A list that names companies is also one more expression that `the_names_of_companies_stay_out_of_the_workflow_log` allows | those three tests fail |
| the messages beside `A_LIST_IS_SET` and `every_list`, which say what to set when nothing is | its setting | nothing notices |
| the [front page](../README.md), [getting started](getting-started.md), [the fetcher's page](../fetcher/README.md) and the tables of variables and secrets in [the scheduled functions](../infra/README.md#5-github) | the sentences that name every source or its setting; the fetcher's page also says what each source gives and the order of a run | nothing notices |
| *Source* and *Board* in [the glossary](glossary.md) | its name, and what one board of it is | nothing notices |
| [what the job board does](what-it-does.md), and `changed_since_rated` in `leads/listing.py` | the sentences saying that Greenhouse alone publishes its forms, and alone dates a posting's change, if this source does either | nothing notices |

If a person can paste a link to it, there is more:

| Where | What | If you forget |
| --- | --- | --- |
| `LinkSource` in `table_codes.py` | its name, and [its form of address](#adding-a-form-of-address) | its links are refused |
| a migration in `backend/migrations/versions/` | its name in the check on `pasted_links`, which is made from `LinkSource` | `test_schema_catalog.py` fails. Once it is there, a test of the fetcher fails until the fetcher has that source |
| `frontend/src/api/links.ts` and `frontend/src/components/links/LinksPanel.tsx` | its name, in two lists | the type check fails |
| `LinksPanel.tsx`, `links/routes.py`, [what the job board does](what-it-does.md) and the [front page](../README.md) | the sentences that name such sources | nothing notices |

## Adding a form of address

Add a `_Form` in `links/addresses.py`, and the addresses it takes and refuses in `test_link_addresses.py`. An address pasted as a link is never requested, stored, logged or answered back: only the source, the board and the posting it names are kept.

## Adding a title family or a place

A language or a framework that a title may name is added here too, since the search finds software work by it.

### A family

A family holds the titles that employers use for one kind of work, so that looking for one finds the others.

1. **Its titles**, in `FAMILIES` in `job_search/title_families.py`, each in the fewest words that name it, since every longer title that holds them all belongs too. A test fails when one of them does not find the others.
2. **Its postings**, for a new made-up person in `tests/search_examples.py` who wants one of the titles: some that the search should keep, and some that it should leave out, such as those of other work with a like name. For a title added to a family that has a person there, add them to that person's. Nothing notices when they are missing.
3. **Its name** under [Searches](what-it-does.md#searches), where the page counts the kinds of work that find each other's titles and names each. Nothing notices when it is missing.

### A place

1. **Its name**, in `job_search/place_names.py`: an American city in its metropolitan area in `METROS`, a country or a city abroad in `COUNTRIES`, and another name of a city abroad in `OTHER_NAMES`. A test fails when a name is written so that it can never be read, as with an accent.
2. **A row for a city** in `CITIES` in `tests/search_examples.py`, with places as postings write them: in or around it, elsewhere, and those that do not say. The search and the order of the leads are both tested against that table, so that they read a place alike. `COMPANIES`, below it, does the same for the names of companies, so a new place needs no row there. For a country, add a row to `KEPT` and one to `LEFT_OUT` in `test_places.py` instead. Nothing notices a place with no row.

### A language or a framework

The search and [the title filters](what-it-does.md#title-filters) both read `titles/languages.py`, and each is told separately of a word that also means something else.

1. **Its spellings**: a language's in `_WRITTEN`, and a framework's in `_WRITTEN_IN`, beside the language it is written in. The search then finds "Rust Engineer" and "React Developer" as software work.
2. **For the search**, if the word belongs to another trade or is an everyday one, as "spring" is: `_OTHER_WORDS` in `job_search/title_families.py`, and the set of the same words in `test_searches.py`, which fails until the two agree. The search then takes no title for software work because of that word.
3. **For the filters**, if a language is an everyday word: the words beside which it is no language, in `_NOT_BEFORE` and `_NOT_AFTER`. Without them, a language named Crystal would drop "Software Engineer, Crystal City" for anybody whose skills name only other languages. Nothing notices, so add such titles to [the invented ones](#adding-a-kind-of-drop). A framework in a title drops nothing.

## Adding a purpose of usage

1. **Its name** in `Purpose` in `table_codes.py`, with a migration, since the table of usage has a check made from it.
2. **The request** goes inside `counted(...)`, before anything reads its reply.
3. **The module that asks**, in `COUNTED_BY` in `test_usage_counting.py`, with the one that counts it. The test fails until it is there, but it looks at whole files. A second, uncounted request in a module already named passes it.
4. **What it is likely to cost**, in `Estimates` in `provider_choice/cost_estimates.py`: most often, and at the longest. The same names go in `LikelyCosts` in `provider_choice/routes.py`, and how many a day may have in `ProvidersToChoose` beside it. A test asks for each. When `provider_choice` imports a feature for the first time, the two go in [`TIES`](#where-a-new-module-goes).
5. **The files to write again by their commands**: the [API description](../backend/README.md#the-api-description), which a test compares with the app, and the types made from it. Then [what each provider is sent](#adding-a-model-provider) (step 5 there), where a test asks for a request of each purpose.
6. **The web app**: its words in `frontend/src/api/usage.ts` and `frontend/src/components/modelKey/UsagePanel.tsx`, which the type check asks for once the types are new. `KeyCosts` in `frontend/src/components/modelKey/KeyStepParts.tsx` shows what it is likely to cost, which a test asks for. How many a day may have goes in the same line of the page, which nothing asks for.

An estimate comes from the service's own limits and texts, and replies of an assumed length. A model is priced once, in its provider's module, and the pages hold no price.

## Adding a kind of drop

Measure a change to a check, to a list of words or to how a title is read, which is in `titles/`, with `tests/invented_titles.txt`. It holds made-up titles, each with what the rules of five made-up people should say of it, and a test fails for each title judged otherwise.

1. **The check**, a function in `title_filters/checks.py` that takes a `Seeker` and returns a `Check`, and its place in `CHECKS` in `title_filters/search_and_checks.py`. The checks are asked in that order, and the first to drop a posting gives the reason that the person reads.
2. **Its name** in `DropKind` in `table_codes.py`, with a migration, since the table of dropped postings has a check made from it. `test_schema_catalog.py` fails until there is one.
3. **The two sentences in the code that list the kinds**: the comment above `DropKind`, and the description of `kind` in `title_filters/preview.py`. Nothing notices when they are out of date.
4. **The files to write again by their commands**: the [API description](../backend/README.md#the-api-description), which a test compares with the app, and the types made from it.
5. **The web app**: `frontend/src/api/filters.ts`, and the sentences of two files in `frontend/src/components/filters/`: `FilteredList.tsx`, which says why, and `DroppedPostings.tsx`, which says what lets it back. With the new types, the type check asks for all three. Nothing asks for the sentence and the comment in `FilteredOutPanel.tsx`, in the same folder, which list the kinds too.
6. **What a person can read of it** under [Title filters](what-it-does.md#title-filters): a row of the table, and a line in the list of what lets a posting back. Nothing notices when either is missing.

## Adding a limit the web app says too

The web app says many of the service's limits before it sends anything, such as the longest title or the most skills, so it holds a copy of each. A test compares each copy with the API description.

1. **The service publishes it** where it checks it. `text_up_to` and `list_up_to` in `text/length_limits.py` make the check of a short text or a list and put its number in the description; `Published` does it for a check of another kind. A number that belongs to a route, such as the most that it lists, goes in the route's `openapi_extra`. A smallest or a largest number is there already, from the field's own `ge` and `le`.
2. **The web app's copy** goes in `frontend/src/api/serviceLimits.ts`, or in `profileLimits.ts` beside it for the profile, and nowhere else.
3. **Its place in the description** goes in `PLACES` in `frontend/src/api/numberLimits.test.ts`. The type check fails while one of the two files has a number with no place.

In the API description, the limits from `text_up_to` and `list_up_to` have names of their own, `x-longest-taken` and `x-most-taken`. A `maxLength` would be false: the service trims and composes a text, and drops a list's repeats, before it counts. `maxItems` is the most items that may be sent, which is more.

Nothing notices a copy written anywhere else, or inside a sentence.

## Adding a refusal the web app tells apart

The web app shows most refusals as the service words them. A few it tells from the others of their status by the sentence: a mark that was already gone counts as taken back, where another 404 is a failure.

1. **The sentence** goes in `web/recognized_refusals.py`, once as a type and once as the constant the route raises, with a body that has it. The backend's type check compares the two.
2. **Each route that raises it** declares that body in its `responses`, and not `Refused`. Nothing notices a route that declares one and raises another.
3. **The web app's copy** has the type of that body's `detail`, as `NO_SUCH_LEAD` in `frontend/src/api/leadRefused.ts` has. Its type check then fails when either side is reworded alone.
