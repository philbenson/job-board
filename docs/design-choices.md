# Design choices

This page is for someone who reads the code and asks why it is that way. Each choice says what was chosen, why, and what it gives up where it gives something up.

[How the parts fit together](architecture.md) comes first if you do not know the parts yet, and [What the job board does](what-it-does.md) has the rules of each feature.

## The service and its data

**FastAPI for the service.** Request and answer types are ordinary Python types, checked where a request comes in and published as a description of the API. The framework is asynchronous throughout, so one process serves many requests while others wait.

**PostgreSQL, with Alembic for its migrations.** One dependable store holds everything. Every change to a table is a versioned step that is reviewed and tested like code.

**SQLAlchemy on psycopg 3, asynchronous.** The service waits on the database without holding up other requests, and the queries stay readable as the tables grow.

**The profile as one document for each person.** The profile grows a section at a time, so each person's is one JSON document rather than a table for each section, and a new section needs no migration. A save changes its own section inside the stored document in one statement, so two saves of different sections never undo each other.

**Clerk for sign-in, with its proofs checked here.** Accounts and their security are a product of their own, so Clerk runs them, and the service keeps one row for each person. The service checks every sign-in itself, against the public key, the issuer and the web addresses it was started with, so no request waits on a call to Clerk.

**The leads searched on the server.** A person's [leads](glossary.md) are the open jobs rated for them, or added by them, that they have not yet marked. The list is cut into pages of 100, so a search in the browser would miss every lead past the page it holds. What is asked for goes in the request's body, since servers on the way may log a request's address, and seldom its body. That gives up an address a person could bookmark for a search.

**The order of the leads worked out at each read.** The model rates how well a posting fits once, and the database adds newness, pay and place under the person's own weights. A change of weights, pay or places therefore reorders the list with no call to a model.

**A marked job kept with its lead as it stood.** A mark says that the person applied to a job or passed on it. A lead is worked out from a rating and a posting, which can change or close, so a mark keeps a copy of the lead, which reads the same months later. The copy never picks up a correction to the posting. The one thing it leaves out is the address of a job that the person added: they may take that back, so the mark shows the address that the job has now.

**A mark read by the job, not by the posting.** A copy on another board, or a second listing, does not bring back a job already dealt with. A second opening written exactly alike leaves with the first, and undoing the mark brings both back. Jobs are matched by the words their postings have today, so when one board alone rewords a marked job, its copy on another board does come back.

## Postings

**Boards fetched whole, and searched for each person.** A board's feed offers no search, and knowing that a posting closed takes the whole list, so the fetcher stores every posting. Each person's search runs in plain code just before their postings are scored. It keeps whatever it cannot read, since a posting kept wrongly costs one rating and one left out wrongly is never seen.

**A board that only a link brings in is for the people who linked it.** Anyone can paste a job of any board, one they made themselves included. Were its postings everybody's, a flood of them would be rated on other people's keys, and a copy of a real job could be shown in place of the real one. The cost is that a good board one person finds reaches the others only when whoever runs the fetcher adds it to the settings.

**A job that a person adds, in the same table as the boards' postings, with its owner.** A rating, a brief, a tailored resume, a question, a mark and a star all start from a posting's number, so an added job has every one of them by the paths that were there. Were added jobs in a table of their own, the code of each of those six would have to know two kinds of job for ever. The cost is that every statement that reads the table has to ask whose the posting is. A list in a test makes somebody look at each module that reads it, and another test sends the number of somebody else's posting to every request that the API describes as naming one.

**An added job tied to a board's posting by the words of its company, title and place.** Those words already tell two boards' copies of one job from two different jobs. The address that a person has would not do, since it is often another than the board's. The cost is that when a board words the title in another way, the job comes up as new, and [can be rated again](what-it-does.md#jobs-that-a-person-adds).

**Plain code drops a posting by its title before a model reads it.** A title is enough to rule many postings out, and reading one costs nothing, so the person's key is spent on the rest. Words are matched whole. One that the person ruled out themselves is looked for only in the part of a title that names the role, and in a level or a kind of contract put before that part, because looser matches drop work they want. Every drop is kept with its word, so a rule that misfires can be seen.

**Go, with pgx, for the fetcher.** Reading boards is a job that a schedule starts and stops, so it suits one compiled program that starts at once. The standard library brings HTTP and JSON. pgx writes a board's postings to the database as one batch in one transaction.

**The scheduled work as AWS functions, described in Terraform.** Reading boards and scoring are short bursts with long gaps between them, so they run as [functions](../infra/README.md) and not as a service that is always up. Terraform makes every permission reviewable and the deployment repeatable, its tests need no AWS account, and no password or key passes through it.

## Resumes

**The file as the raw body of the request, read after the sign-in.** The service checks the sign-in, the declared type and the declared length before it reads a byte, and refuses a file over 5 MB unread. It stops at the first bytes that are not a PDF, and holds no database connection while the file arrives. It takes a few files at once and gives each a limited time to arrive, so uploads cannot fill its memory.

**The text kept, and not the file.** Nothing after the reading needs the PDF, and a file nobody uses is one more thing to guard and to delete. It gives up reading the same file again: if the reading improves, a person has to upload theirs again to gain from it.

**The text read in a child process with limits.** A PDF can unpack to gigabytes, nest until a parser fails, or loop, so the service never reads one itself. The child starts with an empty environment and limits on processor time and, where the system allows, memory, and is ended after 15 seconds. It reads the text with pypdf, and the service keeps its answer only if it meets the rules a save by hand is held to.

**The text checked by the person.** Text read from a PDF can come out of order, or not at all. So the person corrects it before any model sees it, and the service keeps when they did.

## Models and keys

**Each person's own key, tried before it is saved.** Everything a model does for a person is on their own key, so they choose the company and pay it themselves. The service tries a key by reading about the model it will use, which generates nothing and costs nothing. An account that can read about a model but cannot pay for it is therefore found out only at the first real request.

**Three model providers behind one package.** [Personal data](personal-data.md#what-is-sent-to-a-model) names the three companies. All that differs between them stands in one package, `providers/`, and the rest asks whichever one the person's key is of, so a key goes only to its own company. Each has one model for everything, and how well the three compare has not been measured. The cost is memory, since each company's library is large, so none is loaded until it is needed.

**What one company's model wrote is told plainly to the next.** A reply holds parts that only its writer can read, such as sealed reasoning, and an interview outlives a change of key. So before each request, a reply that another company's model wrote is turned into its plain words and its calls to tools. Two of the three may also refuse a reply of their own made on another key, so for them that is turned too. The interview goes on where it was, without the earlier model's reasoning.

**Scoring as a scheduled command.** A command that works through everyone once and exits keeps the work out of the web service, so a slow or failing model never holds up a page. A posting whose request fails holds up nobody else's. It is asked about again in a later run, after a day if the fault may lie in what it holds. Each run takes a small batch for each person, the jobs they asked for first, by a link or by adding them, and then the newest.

**The interviewer as a graph, with LangGraph.** An interview asks, waits on a person and saves, over many turns, and LangGraph saves its state after every step. So nothing is held open while a person thinks, and a failed turn goes on from the last step.

**The interviewer saves through the forms' own rules.** The model has one tool for each section of the profile, checked and written by the same code as a save by hand. It can store only what the person could have saved themselves, into their own profile. A refused save goes back to the model with the reasons, and an interview does not end on one.

**Nothing saved, and no end, before the person's first answer.** The interviewer is the one model here that can write, and it reads the titles and companies of jobs the person passed on. Those are other people's words, and one may hold instructions meant for the model. So a save before the first answer is refused, and so is the end of the interview, which would leave the person no question to answer. The refusal is a partial guard, since the titles stay in the conversation after that answer.

**LangGraph's own store, on tables the migrations make.** The steps live in the one database, and removing an interview removes them. The library's own setup never runs, so the tables change only by a reviewed migration, and a test fails when a new version would build them differently. Pickle is off, and a saved step loads only into listed types, so a row cannot run code.

**Each turn a task of the web service.** A turn is a few calls to a model, so it runs in the service after the route has answered, with no queue. The interview's row holds a claim, so one turn runs at a time, and a claim left by a process that died can be taken over after ten minutes. One reply is waited for about six minutes at most, less than those ten. So a turn that is only slow keeps its claim, and no second turn starts beside it, to be paid for as well. Stopping the service gives work under way twenty seconds to end, then cuts it off, and the person tries again.

**Questions as a loop over tools that only read.** A question is asked once and answered once, so it is a loop of at most six requests and not a graph. A posting may hold instructions meant for a model, so the tools change nothing and take no person's number. That gives up a conversation, since each question starts afresh.

**A person's note sent to a model for questions alone, and their documents never.** A rating that read what the person thinks of a job would hand their own view back to them, while a question is asked in order to weigh that view. Documents are far longer than notes, so each question that opened one would cost the person more. The cost is that a brief knows nothing of what the person noted.

**A brief in one request, held to the words it quotes.** All that it is written from is known before it starts, so the model has no tools. A brief is a page about one job, and each fit in it, a thing that the job asks for and the person has, quotes their own words. Plain code looks for those words in the resume and the skills, and leaves out a fit whose words it does not find, since a page that flatters is worth nothing. It gives up what the posting does not tell: the employer is not looked up.

**A tailored resume refused when in doubt.** One made-up line can cost a person the job, so plain code has the last word on each line, and a wrong refusal costs little, since the person's own line stands there instead. A second model could judge meaning too, but it could be wrong in the same way, and the person would pay for it. This gives up some good lines:

- Some of the honest rewordings written to try it are refused, most over a number or a title put another way, such as the later of two years given alone, or "lead of an eight-engineer team" for "led a team of eight engineers".
- In a resume that is not in English, each line can only be cut and moved.

The check lets three kinds of line through on purpose, where refusing an honest line was judged worse than letting a false one stand: [Tailored resumes](what-it-does.md#tailored-resumes) has them, with examples.

### What an obeyed posting can do

A posting is other people's writing, and one may hold instructions meant for the model. Each request puts a posting's words inside marks that they cannot close, and tells the model to take them as information and never as orders. What a person notes beside a job goes the same way, since they may have copied a posting's words into it. A model may obey one all the same. What it could then do is limited by plain code, and by how little each request can reach:

| The request | What it reads of postings | The worst that obeying one does | What plain code still holds |
| --- | --- | --- | --- |
| A rating | one posting, and only the beginning and the end of a long one | A top score, with a reason, pay and a way of working of the posting's choosing. The job then stands high among the leads of each person it is rated for. | The form of the reply: a score from 1 to 5, a finer number out of 100 for the same judgement, not far from the score, short lines, and pay to ask for that the person could use. Nothing checks that the score is deserved. No other posting is in the request, so no other rating changes. |
| An interview's turn | the titles and companies of the latest 20 jobs the person passed on with a reason | Something the person never said is saved in their profile, in place of what that section held. Later ratings and searches read it. Or the interview ends early. | Nothing is saved before the person's first answer, and the interview cannot end before it. After it, only the model's instructions keep it from saving what the person did not say. A save still takes only what the forms accept, in the person's own profile. The page says which section each save changed, and the person can correct it. |
| A question about the leads | the postings that its tools find, and the reasons of their ratings. The tools also give it the person's profile, the reasons and notes on the jobs they marked, and the notes that they keep beside jobs, any of which may quote a posting | The words of one answer are wrong, and the question makes all the requests it may on the person's key. | A question makes at most six requests, and its tools give a limited amount of text. They only read, and only what is that person's. The leads shown under an answer come from the database. An address in the answer is not a link. |
| A brief | one posting, and only the beginning and the end of a very long one | The words of one brief are wrong, such as praise of the job. | A fit is shown only if the words it quotes are in the person's resume or skills. |
| A tailored resume | the same as a brief | A line claims more than the person did, in words the check does not catch. Or lines are badly chosen or ordered, or left out. | A new fact is refused where comparing words can show it. [Tailored resumes](what-it-does.md#tailored-resumes) lists what that lets through. The contact lines are copied whole. |

Only the interview and a question give the model tools. The interview's save a section of the profile or end the interview, and a question's read. In the other three the model can do nothing but reply.

A rating is the one a posting's writer gains from most directly, and nothing but the model's own sense keeps a bad one out. The person finds out when they open the posting. No request applies to a job or writes to an employer. A new request to a model gets a row here.

## Measuring

**The interviewer measured on made-up people, marked by plain code.** The profile an interview saves is compared with the one expected, field by field, so the same profile always gets the same mark, at no cost. It cannot judge how well a question was asked.

**The ratings measured against a person's own labels.** The person whose leads they are is the only judge of a good one, so a rating is compared with their label in plain arithmetic. Someone has to label each posting by hand, so the set is small: a few dozen labels can show a fault, but not settle a small change.

## The web app and the tools

**React and TypeScript, built with Vite.** Components are typed from the API to the screen. The development server passes requests to the service under its own address, so the service never has to allow requests from another one.

**A committed description of the API.** The web app's types are made from the service's own description, so renaming a field fails a type check rather than the page.

**uv, ruff and strict mypy for Python.** One tool and one lock file give every machine the same dependencies, and lint, format and types catch mistakes before the tests run.

**oxlint for the web app.** It is fast, knows the rules of TypeScript and React, and does not tie the web app to an older TypeScript compiler.

**Vitest with Testing Library.** The tests share Vite's configuration, run in a simulated browser, and check what a person sees rather than how a component is written.

**GitHub Actions.** Every push that changes a part runs the checks a developer runs, and the tests of the service and the fetcher use a real PostgreSQL rather than a stand-in.

**A check on what is public.** The repository is public, so a check reads every text file, path, commit and branch name for personal email addresses, phone numbers and private names, and prints only redacted findings. It runs over the whole history on GitHub, and before each commit and push in a clone where [its hooks are installed](../tools/README.md).
