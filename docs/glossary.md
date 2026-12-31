# Glossary

This page is for a reader who meets a common word here that seems to mean something of its own. It gives the job board's own words, for the pages and the code alike. [What the job board does](what-it-does.md) has the exact rules.

## Postings and where they come from

| Word | What it means here |
| --- | --- |
| Source | a site or service that many employers list their jobs on: Greenhouse, Lever, Ashby or Jobicy. In the code, a job that a person added has the source `own` |
| Board | one employer's list of open jobs at a source, always read whole. Jobicy, which lists many employers' jobs, counts as one board, though its feed lists only the last week's jobs |
| Job board | this project. A job board, in general, is a site such as Greenhouse, or one employer's list there |
| Posting | one job as one board lists it, or as a person added it |
| Head, of a posting | its title, company and place, and whether the source marks it as remote, hybrid or on-site, without its description. The search and the title filters read no more than this |
| Job | what one posting offers, or several on different boards whose company, title and place read alike |
| Copy | another board's posting of the same job. The code calls it a twin if the two were also open at the same time |
| Link, or pasted link | a posting that a person named by pasting its address. The address itself is not kept |
| Added job, or job of one's own | a posting that a person added themselves, which no other person who uses the service sees. It gives way to a board's posting of the same job |
| Run, of the fetcher | one start of the program, which reads the boards and exits. The table `fetch_runs` holds one row for each board it tried, not for each run |

## What is rated for a person

| Word | What it means here |
| --- | --- |
| Reach | a board's jobs reach a person if the fetcher's settings name the board, or if one of the person's own links does. A job that they added reaches them alone. The code says of a posting that reaches a person that it counts for them. A search reaches a posting whose title and place it accepts |
| Left to rate | what an open posting is for a person when it reaches them, it has a text if they added it, the job has neither a rating nor a mark of theirs, no reply about the posting was unreadable, and it is not waiting a day after a request that failed. Their search and title filters judge it only afterwards, so many postings that are left are never rated |
| Search | the titles and places in a person's profile, which a posting must match to be rated, unless they pasted its link or added the job. The code has it in `job_search/`. What a person asks of the list of leads is a search too, in `leads/search_request.py`, and changes no rating |
| Family | titles that employers use for one kind of work, such as those of software engineering. Looking for one finds the others |
| Role | the part of a title that names the work, as "Senior Recruiter" does in "Senior Recruiter, Security". What stands beside it is a team, a subject or a place. In `infra/`, it is AWS's word for the permissions that a program takes on |
| Level | how senior a title says the job is, with training, such as an internship, the lowest. Looking for a title finds it at the other levels too, but a title that names an internship finds only internships. The title filters may then drop a training or a junior title |
| Filter, or title filter | what leaves a posting out for what its title says. It judges only the postings inside a person's search. The code calls it a check |
| Ruled out word | a word or phrase on a person's list that drops a posting when the part of its title that names the role holds it, unless they look for that title. `title_filters/checks.py` calls the list `own_words`. Elsewhere in the code, a person's own words are anything they wrote |
| Drop | what a filter does to a posting. Each drop is kept with the word that caused it |
| Scoring | the program that rates postings, which a schedule starts. A job that was scored is one that was rated |
| Run, of scoring | one start of it, which takes one batch for one person. Started by hand, it goes through everyone in turn |
| Batch | the postings that one run of scoring takes for one person |
| Rating | what the model said of one posting for one person: the score, the fit, the reason, the matches and the gaps, among others. The table `scores` holds them, and a row for each reply that could not be read |
| Score | how good the posting is for the person, from 1 to 5 |
| Fit | how well the job fits the person, out of 100. In a brief, a fit is one place where they match the job, with the words it rests on |

## Leads and what is done with them

| Word | What it means here |
| --- | --- |
| Lead | an open posting that still reaches the person and that they have not marked, and that was rated for them or is of a job that they added |
| Closed job | a job that was a lead until it closed on every board that the person sees it from, or that they added and then closed. They ask for these in place of their leads |
| Rank | the number out of 100 that the leads are put in order by, unless the person asks for another order. It is made of fit, newness, pay and place, each counting as much as the person's weights say. The web app shows it as "Overall" |
| Mark | a person's word that they applied to a job, or passed on it. The job then leaves their leads. In the rank, which is made of fit, newness, pay and place, a mark is the number from 0 to 1 that each of these four gives, such as the middle mark of one that the posting does not state |
| Star | what a person puts on a lead to keep it above the others. It leaves the score as it was |
| Standing, of a lead | the person's mark and star on its job, as they are now. The web app asks for it when a mark, an undo or a star got no answer, to learn whether it was made. It asks too when the service refused a mark or an undo because the job has another mark by now, to show that one. A pasted link has a state instead, such as open or closed, which `links/link_status.py` works out |
| Update | a stage that an application reached, such as an interview, with its day and a note if the person wrote one |
| Note, on a job | what a person keeps beside a job, in the table `job_notes`. No other person who uses the service sees it. It holds a text of theirs and separate parts, such as their own fit, the pay they know of and links. An update has a note too, which is a line about that stage |
| Document, beside a job | a text that the person brought and keeps there, such as a cover letter, in the table `job_documents`. What a model writes about a job is a brief or a tailored resume, and never one of these |
| Own fit | how well the person finds that a job fits them, from 1 to 5, in their note. The fit is a model's |
| Still weighing | what a job is while the person's note says why they have not made up their mind about it |

## What a model does when a person asks

| Word | What it means here |
| --- | --- |
| Model | a company's language model. In the code, a model is also a class that gives data its shape, as each table has in `models.py` |
| Turn, of the interview | what the interviewer does at the start, and then with each answer, up to its next question. Elsewhere a person's turn is a place in a line: what they asked for waits for what came before it |
| Run, of a model | the work on one thing that a person asked for, such as a turn, a question or a brief. It goes on after the request was answered |
| Question | what a person asks about their leads, and the answer kept with it. The interviewer asks questions too, one in each turn |
| Writing | anything a model writes about one job and the service keeps with it: a brief or a tailored resume |
| Kind, of writing | a brief or a tailored resume. In `model_runs`, a question is a kind too. A drop has a kind too, such as a level |
| Brief | a page about one job: what it is, where the person fits and where not, and what to ask |
| Tailored resume | the person's own resume, cut and put in order for one job |
| Checked resume | the resume's text as the person corrected it. Only this copy is given to a model |
| Estimate | about what a person's key costs them, worked out from the prices its provider publishes and never from a bill. Two packages of the backend make them. `usage` works out what a key has cost, from the tokens counted. `provider_choice` works out what each use of a company's key would cost, such as an interview or a brief. It goes by what the service sends and by its limits, and guesses what those do not tell |
