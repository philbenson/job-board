# Glossary

This page is for a reader who meets a common word here that seems to mean something of its own. It gives the job board's own words, for the pages and the code alike. [What the job board does](what-it-does.md) has the exact rule behind each.

## Postings and where they come from

| Word | What it means here |
| --- | --- |
| Source | a site or service that many employers list their jobs on: Greenhouse, Lever, Ashby or Jobicy |
| Board | one employer's list of open jobs at a source, always read whole. Jobicy, which lists many employers' jobs, counts as one board |
| Posting | one job as one board lists it |
| Job | what one posting offers, or several on different boards whose company, title and place read alike |
| Copy | another board's posting of the same job. The code calls it a twin if the two were also open at the same time |
| Link, or pasted link | a posting that a person named by pasting its address. The address itself is not kept |
| Run, of the fetcher | one start of the program, which reads the boards and exits |

## What is rated for a person

| Word | What it means here |
| --- | --- |
| Reach | a board's jobs reach a person if the fetcher's settings name the board, or if one of the person's own links does. A search reaches a posting whose title and place it accepts |
| Search | the titles and places in a person's profile, which a posting must match to be rated, unless they pasted its link. What a person asks of the list of leads is a search too, and changes no rating |
| Family | titles that employers use for one kind of work, such as those of software engineering. Looking for one finds the others |
| Filter, or title filter | a check that leaves a posting out for what its title says. It judges only the postings inside a person's search |
| Drop | what a filter does to a posting. Each drop is kept with the word that caused it |
| Batch | the postings that one run of scoring takes for one person |
| Rating | what the model said of one posting for one person: the score, the fit, the reason, the matches and the gaps, among others. The table `scores` holds one in each row |
| Score | how good the posting is for the person, from 1 to 5 |
| Fit | how well the job fits the person, out of 100. In a brief, a fit is one place where they match the job, with the words it rests on |

## Leads and what is done with them

| Word | What it means here |
| --- | --- |
| Lead | an open posting that was rated for the person, that can still reach them, and that they have not marked |
| Rank | the number out of 100 that the leads are put in order by, unless the person asks for another order. It is made of fit, newness, pay and place, each counting as much as the person's weights say. The web app shows it as "Overall" |
| Mark | a person's word that they applied to a job, or passed on it. The job then leaves their leads |
| Star | what a person puts on a lead to keep it above the others. It leaves the score as it was |
| Standing | whether a job is marked or starred now, asked when a change got no answer |
| Update | a dated stage or note on a job that the person applied to |

## What a model does when a person asks

| Word | What it means here |
| --- | --- |
| Turn, of the interview | what the interviewer does with one answer, up to its next question. Elsewhere a person's turn is a place in a line: what they asked for waits for what came before it |
| Run, of a model | the work on one thing that a person asked for, such as a turn, a question or a brief. It goes on after the request was answered |
| Question | what a person asks about their leads, and the answer kept with it. The interviewer asks questions too, one in each turn |
| Writing | anything a model writes about one job and the service keeps with it: a brief or a tailored resume |
| Brief | a page about one job: what it is, where the person fits and where not, and what to ask |
| Tailored resume | the person's own resume, cut and put in order for one job |
| Checked resume | the resume's text as the person corrected it. Only this copy is given to a model |
