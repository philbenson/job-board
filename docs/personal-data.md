# Personal data

This page says what the service keeps of a person, what it sends to a model, and what is left after they delete their data. It is for someone deciding whether to use a job board, and for whoever runs one and has to answer for it.

## What is kept, and where

Everything is in the database but the resume's file, which is in a storage bucket.

| What | What it holds | How long |
| --- | --- | --- |
| The person's row | the id Clerk gives their account, and when they first came; no name and no email address | until they delete their data |
| The model key | the key, sealed, with its company, its last four characters and when it was tried | until they replace or remove it |
| The resume | the PDF in the bucket; its size, its date and its text in the database | until they replace or remove it |
| The profile | what they or the interviewer saved | until they change it |
| The interview | the whole conversation, with the text of the resume, the profile and the passed jobs it was given | until they delete the interview |
| Scores | each rating with its reasons, and each posting their title filters dropped, with the word that did it | until they delete their data, or for a drop, until the filters let the posting back |
| Marks, updates and stars | the lead as it stood, their reason for passing, their updates with their notes, their stars | until they take it back |
| Order and filter words | how much each part of the order weighs, and the words they filter titles by | until they change them |
| Links | the job board, the employer's board and the job; never the address they pasted | until they delete their data, a removed link too |
| Questions | the last question with its answer; of an earlier one, when it was asked and how it ended | until the next question; the rest goes when they next ask, once it is a day old |
| Briefs and tailored resumes | the last of each for each job; of an earlier one, when it was asked for and how it ended | until they throw it away or have the next one about that job written; the rest goes when they next ask for one, once it is a day old |
| Usage | how many requests and tokens a day, by purpose and model; not which posting, nor what was said | until they delete their data |

The interview keeps its own copy of the resume's text. Removing the resume leaves that copy, and deleting the interview takes it away.

**The model key is sealed** with AES-256-GCM, under a key that only the service's settings hold. The seal is bound to the person and the company, so a sealed key copied to another person's row does not open. Someone with the database alone cannot read a key; someone with the database and the service's settings can.

Postings, application forms and the fetcher's record of its runs are shared by everyone, and say nothing of any person.

## What is sent to a model

Each request goes to the company whose key the person saved, Anthropic, OpenAI or Google, and to no other. Nothing is sent before the person has entered a key.

| For | What is sent |
| --- | --- |
| Trying a key | the key, and the name of the model it is to be used with |
| The interview | the resume's checked text, the profile, their answers, and the title, company and reason of up to twenty of the latest jobs they passed on with a reason |
| Scoring | the profile, and each posting it rates |
| A question about leads | the question, and whatever the model looks up to answer it: their leads, the postings, their profile, and the jobs they marked, with their reasons and notes |
| A brief | the posting, the profile, and the resume's checked text |
| A tailored resume | the posting and the resume's checked text |

Only text that the person has checked and saved is sent as their resume; the PDF itself never is. The service asks OpenAI not to store its requests. What each company does with what it is sent is in that company's own terms, which the service cannot answer for.

The libraries that send these requests read settings of their own from the environment. The service will not start under one that could send any of this somewhere else, add a credential to a request, or write a request to a log or a file. [Settings the service refuses](../backend/README.md#settings-the-service-refuses) names each one, and the settings of the whole machine that these requests follow.

## What is never kept or logged

- **The address of a pasted link.** The service reads it for the job it names and drops it. It never asks for the page, and never stores, logs or repeats the address.
- **What a person searches their leads for.** It goes in the body of the request, since servers on the way may log a request's address, and seldom its body.
- **What follows the question mark in an address.** The service's access log writes the path alone. With a development instance of Clerk, a sign-in that left the page, as one with Google does, comes back with a credential in that part, as [Clerk's page on its instances](https://clerk.com/docs/guides/development/managing-environments) says (read on December 25, 2026).
- **A key in the clear.** The service never shows a saved key again, only its last four characters.
- **A person's words in the service's own log.** Its lines name a person by a number, and say what failed and how. They hold no resume, answer, question or key. That goes for a failure nobody expected too: when the database refuses a row, or something kept can no longer be read, the log names the table or the field and never what it held. The database's host keeps a log of its own, which a deletion does not reach: by PostgreSQL's default it can quote a row that was refused, and nothing in this repository can change that.

## What a deletion does not reach

[Deleting](what-it-does.md#deleting) takes a person's data out of the database and the bucket as they stand. These can outlast it:

- **The database's backups.** Render keeps enough of a paid database to put it back as it was at any moment of the last three days, or of the last seven on its larger workspace plans. It keeps a backup made by hand for seven days. These are from [its page on backups](https://render.com/docs/postgresql-backups), read on December 24, 2026. A database put back from one holds the people deleted since, so delete them again.
- **Old versions of the files**, if the bucket is set to keep them. Leave that setting off: the service deletes only the current file.
- **Logs and waiting messages**, which name a person by a number alone. The logs of the scheduled functions are kept for 30 days, and a message waiting to have someone's postings rated for 14 at most. How long the service's own logs are kept is up to its host.
- **The names of boards they pasted links to**, which the fetcher needs in order to close those boards' postings. Each is kept with the day the last link to it went, and never with a person or a job.
- **Their last key checks**, for the hourly limit, which a deletion must not start again. The service holds these in its memory alone, by the id Clerk gives their account. They go at the next check anyone asks for once an hour has passed, or when the service stops.

A page left open in another tab can bring a person's row back, since the service makes one at their next request. That row holds only the id Clerk gives their account.

### A file that was being uploaded

If a person deletes their data while a resume of theirs is still uploading, the file can stay in the bucket. Nobody can reach it through the service, since a person who comes back gets a new number, and no number is used twice.

**In one case the log says so.** The upload asks the bucket to take its file back, and the bucket does not answer. The service then writes one line at error level with the person's number, and whoever runs the service removes `resumes/<number>.pdf` from the bucket by hand.

**In three rarer cases nothing says so:**

- the service is stopped after the upload's file is stored and before its row is written;
- the bucket keeps the file without answering for it, after the deletion has removed the file and before it removes the row;
- an upload was cut off before its row on an earlier day, and the service has no bucket set up any more.
