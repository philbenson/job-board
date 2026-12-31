# Personal data

This page says what the service keeps of a person, what it sends to a model, and what is left after they delete their data. It is for someone deciding whether to use a job board, and for whoever runs one and has to answer for it.

## What is kept, and where

Everything in this table is in the database. What the service holds elsewhere, such as in its memory and in logs, is under [What a deletion does not reach](#what-a-deletion-does-not-reach).

| What | What it holds | How long |
| --- | --- | --- |
| The person's row | the id that Clerk, which handles signing in, gives their account, and when they first came; no name and no email address | until they delete their data |
| The model key | the key, sealed, with its company, its last four characters, when it was tried, whether and when it stopped working, and why and when scoring last stopped on it | until they replace or remove it |
| The resume | its text, when the person checked it, whether they corrected or typed any of it, and the size of the PDF it was read from and when that was uploaded; not the PDF, nor its name | until they replace or remove it, though [copies of it stay](#copies-of-the-resumes-text) |
| The profile | what the person saved, or the interviewer, the model that asks them about the work they want | until they change it |
| The interview | the whole conversation with the interviewer, and what the model was given for it: the resume's text, the profile, and the latest jobs that the person passed on with a reason, with those reasons | until they delete the interview |
| Scores | each rating with its reasons, and each posting their title filters dropped, with the word that did it | until they delete their data, or remove the job if they added it. A drop stays until the filters let the posting back |
| Requests for a score that brought none and may have been billed | which posting, why and when | until scoring next runs for the person, once the request is a day old |
| Marks, updates and stars | for each job that the person marked as applied to or passed on, the job and the model's rating of it as they stood then, with how well the person had said it fits them, their reason for passing and the day they applied or passed, where they gave these; their updates, the stages that an application reached, with their notes; their stars; and when each of these was made, though no page shows when a star was | until they take it back, or remove the job if they added it |
| Notes on jobs | what the person wrote beside a job: their note and their own fit, why they are still weighing it, what they mean to ask for or asked, what they know of its pay, its days in the office, whether it means moving, the agency it came through and the technologies it names, how its people rate the workplace, what its application form asks, and the addresses of other pages about it | until they empty the note, or remove the job if they added it |
| Documents beside jobs | those that the person brought, such as a cover letter: the kind, the title and the text of each, and a few words about it and the day it was written, where they gave them | until they remove it, or remove the job if they added it |
| Order of the leads, and filter words | how much fit, newness, pay and place weigh in the order of the person's list of jobs, and the words they filter job titles by | until they change them |
| Links to jobs | of each posting whose address the person pasted, to have it rated: the site, the employer's board there and the job; never the address itself | until they delete their data, a removed link too |
| Jobs that they added | what they gave of each: title, company, place, kind of workplace, web address, text, pay, and the days it was found, published and closed | until they remove the job, with all that they have on it. The last question's answer, and an interview that read why they passed on it, can still name it |
| Questions about their leads | the last question with its answer; of an earlier one, when it was asked and how it ended | until the next question; the record of an earlier one goes when they next ask, once it is a day old |
| Briefs and tailored resumes | the last of each for each job: a brief, which is a page a model writes about the job, with the words it quotes from the resume, and a tailored resume with every line of the resume it was made from; of every other one they asked for, which job it was about, when they asked and how it ended | until they throw it away, have the next one about that job written, or remove the job if they added it; the record of any other goes when they next ask for one of its kind, a brief or a tailored resume, once it is a day old |
| Usage | how many requests and tokens a day, by purpose and model; not which posting, nor what was said | until they delete their data |

**The resume's file is read once, as it is uploaded, and is not kept.** The service holds it in memory until its text is read, and writes it nowhere.

**The model key is sealed** with AES-256-GCM, under a key that only the service's settings hold. The seal is bound to the person and the company, so a sealed key copied to another person's row does not open. Someone with the database alone cannot read a key; someone with the database and the service's settings can.

**Nothing else is sealed.** Whoever runs the service can read all of it in the database, and has the settings that open the model key too. Whoever holds a copy of the database can read all but the key. No other person who uses the service is shown any of it.

The fetcher is the program that reads job postings from employers' boards. The postings it reads, what it counts in their application forms, the boards its settings name and its record of its runs are shared by everyone, and say nothing of any person. A job that a person added stands in the same table as those postings. Its row has that person's number, and is deleted with their data.

### Copies of the resume's text

Removing the resume, or replacing it, takes its text from its own place alone. What was made from it stays:

| What stays | What it holds of the resume | What takes it away |
| --- | --- | --- |
| The interview | the whole text | deleting the interview |
| Each tailored resume | the whole text, with the lines left out of the tailored one, by which the web app says when the resume has changed since that one was written | throwing it away, or having another written for that job |
| A brief | the words it quotes to show where the person fits | throwing it away, or having another written for that job |
| The profile | what the interview or the person put there | changing the profile |

Deleting all their data takes every one of these at once.

## What is sent to a model

Each request goes to the company whose key the person saved, Anthropic, OpenAI or Google, and to no other. Nothing is sent before the person has entered a key.

| For | What is sent |
| --- | --- |
| Trying a key | the key, and the name of the model it is to be used with |
| The interview | the resume's checked text, the profile, their answers, and the title, company and reason of up to twenty of the latest jobs they passed on with a reason. The web addresses that begin with `https://` or `www.` are left out of the reasons |
| Scoring | the profile, and each posting it rates; of a job that the person added, its text and what they said of it, but not its web address, nor the days it was found, published and closed |
| A question about leads | the question, and whatever the model looks up to answer it: their leads, their closed jobs and the postings, with the days each was published and closed, but without the address of a job that they added; their notes beside jobs; the jobs they marked, with their reasons, and their updates with what they noted on each; and their profile. The web addresses that begin with `https://` or `www.` are left out of the notes, the reasons and the updates |
| A brief | the posting, the profile, and the resume's checked text |
| A tailored resume | the posting and the resume's checked text |

**A note beside a job is sent for one purpose: to answer a question about leads.** The company whose key the person uses is sent the whole note on each job that the model reads in full. For a job in a list, it is sent the person's own fit and why they are still weighing it. The web addresses that begin with `www.` or with a scheme, such as `https://`, are left out. An address written with neither, such as `example.com/jobs`, stays. An address is left out only up to its first letter that is not a plain English one: of `https://example.com/café/menu`, `é/menu` stays. An address copied from a browser usually has `%` and digits in place of such a letter, and is left out whole. Of a link that they listed in the note, only the name they gave it is sent. No other request holds anything of a note.

**A reason for passing on a job, and what was noted on an update, are sent without those addresses too.** A question about leads can read both. The interview reads the latest reasons, and no update. No other request holds either.

**An address anywhere else in a person's own words is sent as they wrote it.** That is so in the resume, the profile, an answer to the interviewer, a question, and what they said of a job that they added. Only what they put in that job's field for its address is not sent.

**A document beside a job is never sent to a model.**

Only text that the person has checked and saved is sent as their resume; the PDF never is. The service asks OpenAI not to store its requests. What each company does with what it is sent is in that company's own terms, which the service cannot answer for.

The libraries that send these requests read settings of their own from the environment. The service will not start under one that could send any of this somewhere else, add a credential to a request, or write a request to a log or a file. [Settings the service refuses](../backend/README.md#settings-the-service-refuses) names each one, and the settings of the whole machine that these requests follow.

## What is never kept, shown or logged

Not all three hold of each of these: the item says which do.

- **An address given in a field made for one.** Two kinds are stored: the address of a job that the person added, and those in the fields of their note on a job. The service never opens one, never logs it, shows it to no other person, and leaves it out of what it sends to a model. A mark and an answer keep no copy of the job's address, so it is gone once the person takes it away. The address of a pasted link is treated the same way, and is not stored or repeated at all: the service reads it for the job it names, and drops it. An address typed among other words is kept with those words, and [can be sent with them](#what-is-sent-to-a-model).
- **What a person searches their leads for.** The service neither keeps it nor logs it. It goes in the body of the request, since servers on the way may log a request's address, and seldom its body.
- **What follows the question mark in an address.** It is never logged: the service's access log writes the path alone. With a development instance of Clerk, a sign-in that left the page, as one with Google does, comes back with a credential in that part, as [Clerk's page on its instances](https://clerk.com/docs/guides/development/managing-environments) says (read on December 25, 2026).
- **A key in the clear.** The service keeps a key encrypted, never logs it, and never shows a saved one again, only its last four characters.
- **A person's words in the service's own log.** Its lines name a person by a number, and say what was done, or what failed and how. They hold no resume, answer, question or key. That goes for a failure nobody expected too: when the database refuses a row, or something kept can no longer be read, the log names the table or the field and never what it held. The database's host keeps a log of its own, which a deletion does not reach: by PostgreSQL's default it can quote a row that was refused, and nothing in this repository can change that.

## What a deletion does not reach

[Deleting](what-it-does.md#deleting) takes a person's data out of the database as it stands. These can outlast it:

- **The account they sign in with.** Clerk keeps it, with the email address they gave it. The person can delete it there if the service allows it. They should [delete their data here first](#when-someone-closes-their-sign-in-account).
- **The model key itself.** The deletion takes the service's copy, and the key goes on working until the person turns it off with the company it is from. What was already sent to that company cannot be called back.
- **The database's backups.** Render keeps enough of a paid database to put it back as it was at any moment of the last three days, or of the last seven on its larger workspace plans. It keeps a backup made by hand for seven days. These are from [its page on backups](https://render.com/docs/postgresql-backups), read on December 24, 2026. A database put back from one holds the people deleted since, with their model keys. Whoever runs the service has to [delete them again](deploying.md#putting-the-database-back-from-a-backup) before anything uses it. They know whom by comparing it with the database it replaces. If that one can no longer tell, the service's log can, for as long as it is kept.
- **Resume files that an earlier version of the service kept.** It put them in a storage bucket. This one never looks there, so a deletion leaves them until whoever runs the service [empties the bucket](deploying.md#coming-from-a-version-that-kept-resume-files).
- **Logs and waiting messages**, which name a person by a number alone. One line of the service's log says that the person with that number was deleted. The logs of the [functions that run on a schedule on AWS](../infra/README.md) are kept for 30 days, and a message in their queue, which asks for one person's postings to be rated, for 14 at most. How long the service's own logs are kept is up to its host.
- **The names of boards they pasted links to**, which the fetcher needs in order to close those boards' postings. Each is kept with the day the last link to it went, and never with a person or a job.
- **When they last had a model key checked.** A person can have one checked 10 times an hour, and a deletion must not start that count again. The service holds these times in its memory alone, by the id Clerk gives their account. They go at the next check anyone asks for once an hour has passed, or when the service stops.

A page left open in another tab can bring a person's row back, since the service makes one at their next request. That row holds only the id Clerk gives their account.

A resume still uploading as they delete their data is not kept: the service refuses it, and says why.

## When someone closes their sign-in account

Closing the account at Clerk deletes nothing here, since Clerk does not tell the service. The person's data stays, and they can no longer sign in to delete it. Until it is deleted, postings go on being rated on their model key, which they pay for, and the boards their links name go on being read.

Whoever runs the service can still delete it, by [these steps](deploying.md#removing-somebody), and nobody else can.
