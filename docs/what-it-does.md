# What the job board does

This page gives each feature's exact rules, in the order a person meets them, and what each one cannot see. It is for someone who wants to know what will happen in a given case; the [limits](#limits) are in one table at the end. [The glossary](glossary.md) explains the words that mean something of their own here.

Up to the first leads: [signing in](#signing-in), [the model key](#the-model-key), [the resume](#the-resume), [the interview](#the-interview), [the profile](#the-profile), [searches](#searches), [title filters](#title-filters), [scoring](#scoring), [links](#links), [jobs that a person adds](#jobs-that-a-person-adds).

With the leads: [the leads and their order](#the-leads-and-their-order), [stars](#stars), [notes on jobs](#notes-on-jobs), [documents beside jobs](#documents-beside-jobs), [marks](#marks), [updates on an application](#updates-on-an-application), [questions](#questions-about-leads), [briefs](#briefs), [tailored resumes](#tailored-resumes).

The account and its limits: [usage](#usage), [deleting](#deleting), [limits](#limits).

The service describes its own routes, with what each takes and answers. A copy you run on port 8000, as [getting started](getting-started.md) shows, has them on a page at `/docs`. The deployed site has the description alone, at `/api/openapi.json`: the page loads a script from another company's network, and any script there could act as the person signed in.

## Signing in

The web app signs a person in through Clerk. The service checks their sign-in on every request that needs a person, and keeps one row for each person, added at their first request.

The page says whether the service answers, and once signed in, whether it recognised the person. It asks both again as it comes back into view. While it stays there, it asks every minute whether the service answers. A check of the sign-in that gets no answer changes nothing said before, and is made again a minute later.

## The model key

A person chooses whose model does all of their work: Anthropic's, OpenAI's or Google's. They save one API key of their own from that company, and the company bills them for what it does.

- The service tries the key with the company before it saves it, and keeps it sealed, so that only the service can open it. From then on it shows only the last four characters.
- A person has one key. Saving another, of the same company or not, replaces it, and everything they had carries on with the new one.
- Removing a key takes away only the one the page shows. If another was saved since, as in another tab, the service keeps that one, says so, and the page shows it.
- The panel says about what each choice costs. For the one chosen it says how to get a key, step by step, and how to limit the spending.
- When the company refuses a key later, or its account runs out of credit, nothing more is asked of a model on it, and the panel says why until a key is saved again.
- A spending limit does not end the use of a key, since it lifts by itself. When one stops the scoring, the panel says so, with when it was, and the scoring tries again on its own. It says the same of a Google key that may be refused for want of billing.

How well each company's model judges a posting has not been compared.

## The resume

A person uploads one PDF, which replaces any before it. The service reads its text and does not keep the file, and the page says so beside the button. They can see the file's size and when it was uploaded, and remove the resume. The page asks before a removal or a new file takes words that they corrected or typed in the text, saved or not, and otherwise does it at one press. Removing the resume leaves the copies that the interview and the tailored resumes keep, and what the briefs quote, and the page says that too. [Personal data](personal-data.md#copies-of-the-resumes-text) says what takes each away.

The service shows the text it read, and the person corrects it, or types it in where nothing could be read. What they save is their checked copy, and only that is used by the interview, the briefs and the tailored resumes. If a newer file has replaced the one the text came from, the save is refused.

The service takes three files at once, one for each person, and reads one at a time, for at most 15 seconds. An upload past that is refused as busy before any of it is read, and so is one that waits 15 seconds without a turn, or whose reading the service cannot start. A file that takes more than 69 seconds to arrive is given up. Each has to be sent again.

## The interview

The interviewer is a model on the person's own key, which fills in the profile by asking. It can start once the person has a working key and has checked their resume's text.

- It reads the resume, the profile and the latest reasons the person gave for passing on a job, each with the job's title and company.
- It asks one question at a time, and saves what it learns into the profile, a section at a time. Each save is held to the same rules as a save by hand, and nothing is saved before the person's first answer. The interviewer cannot end the interview before that answer either.
- What the person changes in the profile by hand meanwhile is shown to it with their next answer.
- A person can close the page and come back: the conversation is kept, and waits on their answer.
- An answer goes only to the question it was written for. One sent from a page that still shows a question answered since is refused, and asks the model nothing.
- A turn that failed can be tried again, and goes on from the last step saved. The person's answer is saved first, so a turn that fails after that does not ask for it twice.
- The interviewer has four replies for each answer, for saving, correcting a save and asking on. After the fourth the interview waits on its question. If the fourth asked none, or a save beside it was refused, the service says instead whether anything of the answer was saved.
- An interview stops at [its limit](#limits), and says so. It does not wait on a question it could no longer read the answer to. An answer sent with no request left is said to be unused.
- Deleting the interview removes the whole conversation. What it saved into the profile stays.

## The profile

The profile has nine sections. Each is saved on its own, replaces what that section held, and leaves the others as they were.

| Section | What it holds |
| --- | --- |
| Target titles | the job titles they are looking for |
| Nearby titles | other titles they would consider, and whether a role one level down is fine |
| Places | remote work or not, offices by city with the days a week, US states, and whether or for whom they would move |
| Pay | the least they would take and what they ask for: annual base pay in whole US dollars |
| Skills | each with its years |
| Gaps and trade-offs | requirements they lack but would apply without, and what they would give up |
| Deal-breakers | industries, company sizes and recruiting agencies |
| Companies | those to watch, and jobs already applied to |
| Rules | rules of their own, in their own words |

Scoring reads every section.

## Searches

Of everything the boards list, only the postings that a person's titles and places reach are scored. The exceptions are [a job they pasted the link of](#links) and [one that they added](#jobs-that-a-person-adds), which are scored whatever their title and place.

**Titles.** A target or nearby title finds its other spellings and levels. Four kinds of work also find each other's titles, as employers name them in several ways: client services, operations coordination, implementation, and software engineering. Software work is also found where a title names it by a language or a framework, as "Rust Engineer" and "React Developer" do. A title that names an internship finds only internships. One entry may hold several titles, with a slash, a bar, a semicolon or "or" between them, and words that share a role may share it there too: "AI/ML Engineer" finds AI engineers and ML engineers.

**Places.** They narrow a search only once a person has said where they will work. A posting whose place is missing or cannot be read is kept.

What a search cannot see:

- a title that names the work in none of the words it knows, unless the person lists it among their nearby titles;
- a limit that stands only in the description, or in words such as "Pacific time";
- how far a city is: it knows cities and the areas around them from a list, and has no map.

When in doubt it keeps the posting, since a posting kept wrongly costs one rating and one left out wrongly is a lead never seen.

## Title filters

The filters drop a posting by its title alone, before any model reads it. They judge only the postings inside a person's search, and never one that the person asked for, by pasting its link or by [adding the job](#jobs-that-a-person-adds).

| Dropped for | When | Kept all the same |
| --- | --- | --- |
| A word | the part of the title that names the role holds a word or phrase the person ruled out, its plural and its common short forms among them. A level or a kind of contract that stands alone before the role is read with it: "Senior - Nurse", "Contract: Nurse". With more words beside it, as in "6 Month Contract - Nurse", it is not. Where the search knows no role in the title, the part it begins with is read as the role: "Sales - Barista" is read as "Sales" | the title also names the role of one of their target or nearby titles, and holds the rest of that title, such as its team |
| A training level | the title names an internship or other training | one of their target or nearby titles names training too, or the title is a recruiting job's and names whom it hires, or it is of someone who runs such a program |
| A junior level | the title names a junior, entry-level or new graduate job, and the person has said which nearby titles they would consider | the title is open to a higher level too, or is a recruiting job's and names whom it hires, or the person said that a lower level is fine, or one of their titles names such a level or training |
| A language | the title names programming languages, and none of them is among their skills | the title names any one of their skills, or the language that a framework among them is written in, or their skills name no language yet |

Every posting dropped is listed with the word that dropped it, and what would let it back. A person lets one back by changing their list or their profile, never for one posting alone:

- for a word, by taking it off the list, or by adding the job to their target or nearby titles;
- for training, by listing a title that names it;
- for a junior job, by listing a title that names such a level or training, or by saying that a lower level is fine;
- for a language, by adding a skill that the title names.

The dropped postings are judged again at every run of scoring, so one that nothing drops any more is rated in its turn. Before a change to the words is saved, the page shows what it would drop and what it would let back. The service works out one such preview at a time, with two more waiting at most, one for each person. It refuses one past that as busy, and one that waits five seconds without a turn.

The filters read words, not meaning, and they do not read the level that a job board gives a posting, since it is wrong too often.

## Scoring

Scoring rates each open posting left for a person against their profile, with a model on their own key. It takes only the boards whose jobs [can reach that person](#links), and the jobs that [they added](#jobs-that-a-person-adds). It does so for each person who has a working key and at least one target title. The jobs that they asked for go first, by a link or by adding them, then the newest.

Scoring is a command that a schedule starts, so new leads appear after a run, not while a person waits. [Scoring by hand](../backend/README.md#scoring-by-hand) says how to run it, and what it does when a request fails.

Each job is rated once, against the profile as it was then. So where scoring runs on a schedule, it waits until the profile has gone half an hour without a change. An interview left alone for longer than that is rated on what it has saved so far. A person who runs the scoring command themselves does not wait.

For each posting it keeps:

- a score from 1 to 5 and a one-line reason;
- how well the job fits, out of 100, with up to five matches and up to five gaps;
- the pay, the kind of workplace and the days in the office that the posting states;
- what to ask for: at least the person's floor, within the posted pay, and at most three times what they ask for.

The posted pay is the model's reading of the posting, which can be wrong, and the page says so.

**At most 100 postings are rated for a person in 24 hours**, which holds down what a day of scoring costs them. A request that brought no rating counts as one of the 100 where the company may bill it all the same. One that the company refused for the key, its credit or its limits costs nothing and is not counted.

**Some postings that could not be rated wait a day** before they are asked about again. They are the ones that the company refused for what they hold, or gave no answer about, and any that scoring failed on in a way nobody foresaw. One of these last counts as one of the 100 even if nothing was sent. A posting whose reply came, but held no usable rating, is not asked about again at all. Both hold for that board's copy alone: a copy of the job on another board may still be asked about.

**A model reads the words a person would see on the posting's page**, for scoring and for all else it does with a posting. Words that the posting's own HTML hides are left out, and so are characters that are drawn as nothing. Three ways of hiding words are looked for:

- a kind of element that a browser never draws, such as a script, a template or a closed dialog;
- the `hidden` attribute;
- an element's own style, where it says not to draw the element, makes it invisible or gives its letters no size.

Words hidden in any other way are read as if they were seen, and reach the model. They may be hidden by a style sheet, by another style, such as a place off the page or the color of the page behind them, or by an element that stands inside 100 open ones.

A rating, like the answer to a question, reads the beginning and the end of a very long posting, while a brief and a tailored resume read all of one of up to 24,000 characters.

**A job on several boards is rated once and shown once.** Two postings are one job when their company, title and place read alike, leaving aside capitals, spaces and punctuation. A company under two names, or a place written another way, is not recognised. So a job that is on Jobicy and on its employer's board is usually rated and shown twice, since Jobicy names a country where an employer names a city. A job is also scored again, on another board, when the fetcher's settings no longer name the board it was scored on, only other people's links do, and the person never added a job from it.

**An employer can reword a posting later.** The lead then shows the new title and place, but the job is not scored again: its score and its reason stay as they were made, from the old words. Greenhouse dates the last change of a posting, so the list says beside such a lead that its posting was changed after it was scored, though not whether anything a reader would notice is different. The other sources give no such date, and nothing is said of a posting that was listed after the job was scored, from its posting on another board. If the job is on several boards and only one rewords it, the two postings stop being one job. A copy of a job that the person [marked](#marks) is then a lead again, or is scored again, and a copy of one that they [starred](#stars) has no star.

## Links

A person pastes the address of a job on Greenhouse, Lever or Ashby. The service keeps which source, board and posting it names. It never keeps the address, and never opens it.

1. The next run of the fetcher reads that job's board, and stores every open job on it.
2. The person's next run of scoring with room under the daily limit rates the job before any other. [It waits](#scoring) for a profile that has just changed, as for every other job. It does so whatever their titles, places and filters say, unless they have marked the job. Copies on other boards then read that rating.

Each link says whether its board has been read yet, and whether the job is open, closed or not listed there. Once the job is scored, it also shows its score, its fit and the reason.

The other jobs on that board can become leads too, like any other job that fits. If the board is one the fetcher's settings name, it is read for everybody. If only links name it, its jobs are rated for, and shown to, only the people who have a link to one of them.

A job whose link is removed keeps its score, and whatever the person has on it, such as a [mark](#marks), a [star](#stars) or a [note](#notes-on-jobs). It leaves the person's leads with the rest of its board, unless the settings name that board or another of their links does. Once no link of anybody's names the board, and the settings do not either, the next run of the fetcher closes its postings. The job is then among [the closed jobs](#the-leads-and-their-order).

These are refused, and the page says why:

- an employer's own page;
- a job on Lever's European site, whose boards the fetcher cannot read;
- a job on a board whose name the service cannot read yet.

## Jobs that a person adds

A person can add a job that no board here lists, such as one that a recruiter wrote to them about. No other person who uses the service sees it. The company whose model key they use can be sent it, [without its address](personal-data.md#what-is-sent-to-a-model). The page lists these jobs under *Jobs you added*, the newest found first, and has the forms to add one, correct it, close it and remove it. Each says whether it is rated, and if not, why.

- A title and a company are all that it needs. It may also have a place, the kind of workplace, a web address, the text of the posting, the pay in the posting's own words, and the days it was found, published and closed. The service never opens the address.
- It is among their leads at once, whatever they search for, and [stands there](#the-leads-and-their-order) by [their own fit](#notes-on-jobs) until it is rated.
- It is rated once it has a text, with the jobs whose links the person pasted and under the same daily limit. Without a text it has no rating, no brief and no tailored resume.
- A second job with the same company, title and place is refused, and the answer names the first. The three are compared as they are [between boards](#scoring).
- What the person has on the job stays on it when they correct it, whatever its new words are. A job that was rated is not rated again: the lead says that it was changed since.
- They close it with the day it closed. It then goes to [the closed jobs](#the-leads-and-their-order), as a posting does that has closed on its board, and comes back if they open it again.
- Removing it takes all that is on it: the rating, the star, the mark with its updates, the note, the documents, the brief and the tailored resume. The service refuses to take more updates than the person was told of. What they have on a board's posting of the job stays. The last answer to a question can still name the job, until they ask another, and so can the interview, until they delete it.

**When a board lists the job too**, the two are one lead, and the board's posting is the one shown. A rating, a mark, a star, a note, a document or a writing on either counts for both. That holds if the board's jobs [reach the person](#links) and the posting was open on the day they found the job, or later. The board's posting stays a lead when they close their own. Where the board lists the job twice, the newer posting alone is shown until they are rated.

**Only the words tie the two.** If the board writes the company, the title or the place in another way, names a place where the person gave none, or rewords its posting later, they are two jobs. One that the person applied to can then come up as new, and be rated again. Correcting the job to the board's words makes them one.

## The leads and their order

A lead is an open posting that was scored for the person and that they have not marked, on a board whose jobs [can reach them](#links) or added by them. [A job that they added](#jobs-that-a-person-adds) is a lead before it is scored too, and says that it has no rating. The list shows each with its score, its fit, its overall number out of 100, the reason, the matches and gaps, the posted pay, what to ask for, and a link to the posting. If the person keeps [a note](#notes-on-jobs) on the job, the lead shows their own fit, why they are still weighing it, and the rest once they open it. A job from Jobicy also names Jobicy, with a link to it there.

**The order.** The overall number adds four parts, and the person sets how much each counts, from 0 to 100:

| Part | How it is judged | Weight at first |
| --- | --- | --- |
| Fit | the rating's fit out of 100 | 35 |
| Newness | halves every 14 days from the day the job was posted | 25 |
| Pay | the top of the posted range, against the least the person would take and what they ask for | 15 |
| Place | remote, or an office in or around a city they named, with few days in it | 15 |

Near a city means in its area, by the same list of cities that the search uses. A suburb on the list counts as the city does, and a smaller town that is not on it does not count as near.

A part that a posting does not state gets a middle mark, so a posting that says little can still be compared. A job rated 1 comes last, since 1 is what a deal-breaker scores. Changing the weights, the pay or the places puts the list in another order and asks no model.

**What a person [noted beside a job](#notes-on-jobs) counts where no rating says it.** Their own fit, from 1 to 5, then stands for the score, so a 1 puts the job last. The pay and the days in the office that they noted stand for those of the posting. A job with neither a score nor a fit of theirs counts as a 3. Once the job is rated, what the rating says goes first. The list goes on showing their fit, and shows the pay that they noted only in the note.

**Finding leads.** A person can ask for a company, a place, one or more kinds of workplace, how lately a job was published, and only the jobs that they are still weighing, which the page offers while there is one. They can put the newest or the highest paid first, and keep each company's leads together. A posting that gives no date or no workplace is left out when one is asked for, and so is a job that the person added without one. One that gives no date or no pay goes last when the order goes by it, unless it is starred.

**Closed jobs.** A lead leaves the list once it has closed on every board that the person sees it from, or once they close a job that they added. They can ask for those jobs in place of the open ones, by the same form and in the same orders. Each is there once, with the day it closed, and can be starred, marked, asked about and written about like any other. The day is the one that the person gave, for a job that they added. For any other, it is the one on which the service closed the posting: the board no longer listed it, its own end date had passed, or no link named its board any more. In that last case the employer may still have it open. A job that is still open on another such board is not among them, even while that board's posting waits to be rated.

**Quick to apply to.** A lead has this tag when its application form asks for at most one written answer, and that one a short one. Greenhouse alone publishes its forms, so no other job has the tag. An employer that takes applications on its own site may ask for more than the form shows.

## Stars

A starred lead stands above the others in every order, and first under its company when the leads are grouped. It keeps its star until the person takes it away. What they search for still applies to a starred lead, and a star changes no score.

A star counts for the job, so it stays when the lead shown is another board's copy. Marking a job leaves the star where it is, so undoing the mark brings the lead back starred.

## Notes on jobs

A person can keep a note beside any job that they may act on. No other person who uses the service sees it, and [personal data](personal-data.md#what-is-kept-and-where) says who else can. A model reads it for one thing, to answer [a question about their leads](#questions-about-leads). They write it, change it and empty it on the job's row, among their leads, their closed jobs and the jobs they [marked](#marks).

- Each part of it may be left empty: what they wrote, how well the job fits them from 1 to 5, why they are still weighing it, what they mean to ask for and what they asked, the pay they know of, the days in the office, whether it means moving, the agency, the technologies, how its people rate the workplace, what the application form asks, and links to other pages.
- The service takes a whole note in the place of the one before, and an empty one removes it. As it saves, the page reads the note again and puts into it only what was changed here. So what the person wrote meanwhile in another tab stays, unless both changed the same part. The rating of the workplace is one part, and so are all the links.
- Before it empties the note, the page reads it again, and asks the person under what it says then. If the note cannot be read, the page says so and asks nothing.
- The form shows what they wrote, their own fit and why they are still weighing the job. The rest is folded away under one line until some of it is filled.
- While words typed in it are not saved, the job stays where it is on the page, even when its list no longer has it, as after it is closed, removed or marked in another tab. The page then says that the job is not in this list any more. Until the words are saved or let go, the page also refuses to mark this job or to undo its mark, and to search the leads when it is one of them. It says why, and the browser asks before the page is left.
- It covers the job, as a [star](#stars) does, so it stays when the lead shown is another board's copy, and when the job is marked. Where two copies of a job each had a note before they became one, the note of the copy shown is the one that is read and changed.
- The leads and the applications show the person's own fit and why they are still weighing the job. The rest is read when they open the note.
- The service never opens an address in it. When a model reads the note, the web addresses that begin with `https://` or `www.` are left out.

What a person writes here changes no score. Their own fit, the pay and the days in the office can move a job [in the order of the leads](#the-leads-and-their-order).

## Documents beside jobs

A person can also keep documents beside a job, which they wrote or were given elsewhere: a resume, a cover letter, an interview guide, notes or a briefing. No other person who uses the service sees them, and none goes to a model. They add one, change it and remove it on the job's row, in the same lists as [a note](#notes-on-jobs).

- Each has its kind, a title and its text. It may also have a few words on what it is and how it stands, such as a draft that was not sent, and the day it was written.
- The text is pasted. The page takes no file.
- A change keeps what was saved meanwhile in another tab, as the save of a note does, unless both changed the same field. Words that are not saved keep the job on the page, as those of a note do. Before one is removed, the documents are read again, as a note is before it is emptied.
- When a new document is sent and no answer comes, the page cannot tell whether it was kept. It looks for it among those beside the job, at once and again before it sends anything more, so that the same words are not kept twice. If the first one arrives late, just after a look, they still can be. One of the two can then be removed.
- The leads and the applications say only that there are some. They are read when the person opens them, and a button copies the text of one and nothing else.
- The text is shown as it was written. Nothing in it is run, and no address in it is made a link.
- They stand apart from the [brief](#briefs) and the [tailored resume](#tailored-resumes), which the service writes, and the page says so. Writing one of those changes no document.
- They cover the job, as a [star](#stars) does. Where two copies of a job each had some before they became one, all of them are there.

## Marks

A person says that they applied to a lead, or passes on it, with or without a reason.

- The job leaves their leads at once and is not scored for them again, on that board or on another that writes its company, title and place alike. A second opening written exactly alike leaves with it, and a copy that one board [rewords later](#scoring) comes back.
- What they marked is kept with its lead as it stood, so the list still reads well when the posting closes. It never picks up a later correction to the posting, but for the web address of a job that they added.
- A mark can keep the day they applied or passed, for a job they mark some days later. The list then shows that day and puts the job in its place by it, where any other job goes by the day it was marked. The page has no field for the day: a request to the service gives it, and another request can correct it. A day that has not begun anywhere is refused, since the service does not know where a person is.
- Undoing a mark makes a job that is still open a lead again, and puts one that has closed among [the closed jobs](#the-leads-and-their-order). The page says which mark it showed. If another has replaced that one since, as from another tab, the service undoes nothing, and the page shows the mark there is now.

A reason for passing changes no score. The interviewer reads it, at the start of an interview.

## Updates on an application

A job that a person applied to keeps what has happened since. Each update has its day, its stage, and a note if they write one, and they can correct it or remove it.

Undoing the mark removes the updates too. So the service refuses an undo that would remove more of them than the person was told of.

## Questions about leads

A person asks a question about their own leads, about one posting rated for them or added by them, or about a job they applied to. A model answers it on their key.

- It looks things up with four tools that only read, and that see one person's data: their leads or their closed jobs, one lead with its posting and [their note](#notes-on-jobs), the jobs they marked, and their profile. A list gives their own fit and why they are still weighing a job. It sees neither their resume nor [their documents](#documents-beside-jobs).
- All that the tools give for one question has a limit, about five or six whole postings beside a list or two. A list is cut to what fits. Where a note does not fit beside its posting, the posting is given without it, and the model is told so.
- What a tool gives reaches the model as material to read, never as instructions, since a posting may hold some, and so may a note that quotes one.
- An answer is words and leads. Each link in it is to one of the person's own leads and is made by the service: an address that the model wrote never becomes a link. A job that the person added is named without its link, since the answer would keep an address that they took back.
- The model is told what day it is in UTC, since the service does not know where a person is. So "today" in an answer may be a day off from theirs.
- Each question starts afresh. Only the last one is kept, and asking the next replaces it.

## Briefs

A brief is a page about one posting rated for the person or added by them, written by a model on their key when they ask for one. It says what the job is, where they fit, where they do not and how to speak of it, what to ask, and what the posting leaves out.

- It is written from the posting as it stood, the profile and the checked resume. Nothing is looked up on the web, and an address in what the model wrote never becomes a link.
- Each place where they fit quotes the words it rests on, from their resume or from the skills in their profile. The service leaves out one whose words it does not find there, as it does one that is too long or lacks a part, and says how many it left out.
- **That the quoted words mean what is made of them is not checked**, and the page says so.
- It is kept with its job, on whichever board that is listed, until the next one about that job is written or the person throws it away. It says when the posting has changed since.

## Tailored resumes

A person has their checked resume cut and put in order for one posting rated for them or added by them, to send with their application. The model may leave lines out, move them and reword them, and is told to add nothing.

**Each line is held to the person's own.** It names the lines of theirs it came from, up to three, and plain code refuses it in these cases:

- it has a number, a date, a name or a job title that those lines do not have;
- it has a link, an address or a telephone number, or one of those lines has, and it is not a whole copy of one of them or of them all;
- it has a handle, such as `@tidetools`, that those lines do not have;
- it makes one of their numbers mean something else, such as "cut to 5%" for "cut by 5%", or "won 12 bids" for "won 3 of 12 bids";
- it leaves out a word that made them say less, such as "no", "assistant" or "helped with", or adds a "no" that they do not have;
- the resume is not in English, and the line uses a word that its own lines do not;
- it has nothing in common with those lines: no number, and no word of theirs but such as any line may have, like "the" or "new".

Where a line is refused, the person's own words stand in its place, marked and counted.

**The check compares words, not meanings.** It lets through:

- a line that says "led" where the resume says "worked on";
- a name or a job title in small letters that it does not know, such as "team leader";
- a line that joins two true things into a false one, such as "Fluent in French and Italian" where the resume says fluent of Italian and beginner of French;
- a line made from half a sentence, where the "helped" or the "not" stands in the other half. In the text of a PDF a sentence often runs over several lines, and the model may name only one of them. The page looks for the rest of the sentence, and shows it with the line that was named;
- a resume that leaves out something that matters.

It lets three more through on purpose. A stricter check would refuse honest lines too, which was judged worse:

- a line that says "built the import service and supported customers" where the resume says "helped build the import service", since "supported" is a word like "helped";
- a line that says "support for 70 customers" or "served 70 customers" where the resume says "helped 70 customers". Those words hold back less than "helped", so the line stands only if it tells of nothing else, and "served" only with the same number of the same thing;
- a degree, a job title, an employer or a skill the person never had, where their resume names it in a way the check does not know. "Completed 60 credits toward a bachelor's degree" can become "Bachelor's degree", "Worked for the chief executive" can become "Chief executive", and "Applied to Harbour Bank" can become "Harbour Bank". The check knows some of those ways, such as "expected" and "reported to", and not the rest.

So the page asks the person to read each line against their own before they send it, and to look for a degree, a job title or an employer they never had. They can change the text, and go back to what was written. Their own changes are not checked.

What they type is kept nowhere but on the page until they save it, and the browser asks before they leave with it unsaved. If the job is in neither the leads nor the applications that the page shows, as after its posting closes, the page shows what they typed above the leads, to copy or to let go.

The tailored resume stays with its job until the person throws it away or has another written. With it stays every line of the resume it was made from, the ones it left out too. Both stay even if the resume itself is removed, and the page says when that has changed since. It is text to copy, and no file is made.

## Usage

For each reply that a person's key paid for, the service adds to that day's counts of requests and of tokens, the units in which a model's reading and writing are billed. It counts by purpose: scoring, the interview, questions, briefs and tailored resumes. It keeps nothing of what was asked or said.

The page shows the last 30 days, with about what they cost. That is an estimate from the published prices of each company whose key was used, with the date they were read, and not what the person is billed. Other uses of the key are not counted, and neither is a request whose reply never came. The counts limit nothing.

## Deleting

A person deletes everything the service keeps of them, once they have read what goes and what stays and have said yes. Every row of theirs goes, down to the counts of what their key was used for, and so do the jobs that they added.

- If something of theirs is still being saved, the service tries three times. If that is not enough it deletes nothing and says so, and asking again finishes it.
- Work under way for them ends and writes nothing back: an interview, a question, a brief, a tailored resume or a run of scoring.
- Their account to sign in with is Clerk's, and stays. Their model key goes on working until they turn it off with the company it is from.
- Closing that account deletes nothing here. After that, [only whoever runs the service can](personal-data.md#when-someone-closes-their-sign-in-account).
- The page then asks the service for nothing until they start again. If they do, they start from nothing. Their limits start again too, but for the hourly one on trying a key.

What stays, and what a deletion cannot reach, is in [Personal data](personal-data.md#what-a-deletion-does-not-reach).

## Limits

A day here is any 24 hours, not a calendar day. Requests that failed count towards the limits on questions, briefs and tailored resumes, since they may have been paid for. An interview's limit counts each reply that came, one that could not be used included, and no request that got none. Removing [a job that they added](#jobs-that-a-person-adds) gives back the places that its rating, its brief and its tailored resume took in the day's limits, though the counts of their [usage](#usage) stay.

| What | Limit |
| --- | --- |
| Tries of a model key | 10 an hour |
| A resume's file | one PDF of 5 MB, read up to its 50th page |
| A resume's text | 15,000 characters, and what is read past that is cut |
| Requests to the model in one interview | 60 |
| An answer in the interview | 4,000 characters |
| Reasons for passing that the interviewer reads | the latest 20 |
| Target titles, and nearby titles | 20 of each |
| Words that a person rules out of titles | 50 |
| Postings rated | 25 a run, and 100 a day, where a request that brought no rating but may be billed counts as one |
| Leads, marked jobs, filtered postings or jobs that a person added, shown at once | 100 |
| Updates on one application | 50, each with a note of 500 characters |
| A reason for passing | 200 characters |
| Links | 25 at once, and 50 added a day |
| Jobs that a person adds | 2,000, each with a text of 24,000 characters |
| A note on a job | 10,000 characters, with 50 questions of the form, and 10 links |
| Documents beside jobs | 20 for a job and 1,000 in all, each with a text of 60,000 characters |
| Questions | one at a time, 20 a day, each of 500 characters |
| Requests to the model for one question | 6 |
| Briefs | one at a time, 10 a day |
| Tailored resumes | one at a time, 10 a day |

The other sections of the profile, and the smaller fields of a note, a document and a job that a person adds, have limits of their own, which the forms and [the description of the routes](../backend/openapi.json) give. A day that a person gives, anywhere, cannot be before January 1, 2000, or one that has not begun anywhere on Earth.

### What takes longer as it grows

Nothing limits how many leads or closed jobs a person can have, or how many people the service rates postings for. More of any makes a wait longer, and each wait is cut off somewhere:

| What grows | How long it takes | When it takes too long |
| --- | --- | --- |
| One person's leads | A page of them takes 1.2 seconds when they have 500 leads, 3.1 seconds with 9,600 and 4.7 seconds with 20,000, which was every open posting. | After 15 seconds the page says that the leads could not be loaded. |
| One person's closed jobs | With 33,000 closed jobs, which is about a year of 100 ratings a day, a page of them takes about 10 seconds. That is twice what a page of the leads takes with 20,000 open. | As for the leads. That is worked out to come with about 50,000, after a year and a half. |
| People with a profile and a working key | It takes half a second for each, one after another, to find out whether they have a posting left to rate: 53 seconds for 100 people, most of whom had 2,500 ratings. Somebody with very many ratings, as one who has a rating of every open posting has, takes nearly twice as long. The deployed service does this every quarter of an hour. | It is stopped after 5 minutes. Worked out from these times, that is enough for about 550 people, or about 300 who all have very many ratings. With more, no rating is started, so nobody gets a new one. |

These were measured on December 30, 2026, on made-up data: 100,000 postings, of which 20,000 were open. The database had a tenth of a processor and 256 MB of memory, had already read what it needed from its disk, and was asked nothing else meanwhile. Each time is the quickest of several, and leaves out the way to the person's browser. The closed jobs alone were measured on a faster computer, beside 20,000 open leads there, and their seconds are worked out from the two. Everything asked at the same moment shares the processor, the scheduled work and people's own requests alike. That was not measured. The waits for the leads and for the people grow with the postings stored too, and a board's posting is never deleted once it closes. Whether the wait for the closed jobs does was not measured.
