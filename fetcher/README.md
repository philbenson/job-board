# The posting fetcher

A Go command that reads job postings from [Greenhouse](https://www.greenhouse.com/), [Lever](https://www.lever.co/) and [Ashby](https://www.ashbyhq.com/) job boards, and from [Jobicy](https://jobicy.com/)'s feed of remote jobs, into PostgreSQL, once, and exits. A scheduler runs it; it keeps no state of its own between runs.

For each board it is given, it asks that source's public API once for every posting with its description, checks every posting, and then stores the whole board in one transaction:

- a posting it has not seen before is added;
- a posting it has seen is brought up to date, and marked as seen;
- a posting that the board no longer lists is closed, and reopened if it comes back. [Jobicy's feed](#jobicys-feed) lists only its newest jobs, so a posting missing from it is closed only when its expiry has passed, or when Jobicy, asked about it, says that it is closed or keeps answering that it does not know it.

A board is stored whole or not at all: if the request fails, the answer is not a list of postings in the source's own form, or any one posting fails a check, nothing on that board changes. Every attempt, successful or not, is recorded in the `fetch_runs` table with what it counted, or a short code saying what failed.

One board failing never stops the next, on its source or another, with two exceptions, after which a source is asked for nothing more in that run:

- It answers two of its boards in a row with 429, too many requests.
- It gives three of its boards in a row no whole answer within the 30 seconds each has. A source that is down would otherwise use up a scheduled run's 15 minutes, and the other sources' boards would not be read.

One such board is not enough, since a board that is always like that would keep the boards after it from ever being read. Any other answer from a board of that source starts the count again. Once a source is asked for nothing more, its boards still to come are not attempted: each is left as it was, with a warning in the log that says `outcome=skipped`, with `reason=too-many-requests` or `reason=not-answering`, and no row in `fetch_runs`.

Whoever fills in a board can write anything, so what is kept is bounded:

- A title, a company's name, a place and the pay are each one line of at most 500 characters, or 300 for the pay in Lever's own words. Control characters are dropped, and so are the ones that turn the direction text is read in. Of a posting's places, as many whole ones are kept as fit in 5,000 characters. Greenhouse gives them all in one text, which is one line of at most 5,000 characters, cut between two places.
- An address of more than 2,048 bytes fails its posting, and so the board, since part of an address leads somewhere else. So does a date outside the years 1 to 9999, which the backend could not read back.
- Until a date of publishing still to come arrives, the time the posting was first seen is stored in its place. The newest postings are shown first, and one with such a date would otherwise stay above them all.
- A NUL character, which PostgreSQL cannot store, is dropped from the description, which is otherwise kept as written.

A board that answers with no postings at all succeeds, and closes whatever it listed before, unless its feed lists only recent jobs, as [Jobicy's](#jobicys-feed) does. It is recorded with an outcome of its own, `empty`, and logged as a warning, because a company that has moved to another source can leave a board like this behind.

The tables belong to the backend's Alembic migrations; the fetcher never creates or changes one, so migrate the database first. It checks that the newest table it reads or writes exists before it tries any board, and stops if it does not.

## What each source gives

The four sources name things differently, and each leaves something out. The first column names columns of the `postings` table:

| | Greenhouse | Lever | Ashby | Jobicy |
| --- | --- | --- | --- | --- |
| `company_name` | the company's name | not given | not given | the company's name |
| `location` | one place, as written | every place, parted by `; ` | every place, parted by `; ` | every place it may be done from, parted by `; ` |
| `first_published_at` | when it was first published | when the posting was made, which can be long before it was published | when it was last published, so a posting taken down and put back looks new | when Jobicy published it |
| `source_updated_at` | when it last changed | not given | not given | not given |
| `pay_summary` | not given | the range, as `EUR 62000 to 74500 per year`, where the company fills it in, or else the start of its own words on pay | the board's own summary, as the company words it | the range, in the form Lever's has |
| `workplace` | not given | `remote`, `hybrid` or `on-site` | `remote`, `hybrid` or `on-site` | `remote`: it lists no other kind |
| `source_level` | not given | not given | not given | its tag, such as `Midweight, Senior`, which is often wrong |
| `expires_at` | not given | not given | not given | when the job expires |

Lever gives a description in parts; they are stored as one string of HTML, the opening first, then each list under its heading, then the closing words and the words on pay. The other three's descriptions come whole.

Lever's API can also answer a board in pages. The fetcher never asks for pages: the board could change between two of them, and a posting that slipped from one to the other would be closed while it is still open. One answer is one moment of the board.

An Ashby feed can hold jobs the company has taken off its board and keeps for people sent the link. The fetcher leaves those out.

A company that lists one job on two sources has two rows in the `postings` table: the fetcher merges nothing. The backend decides which of them is rated and shown.

## Settings

All come from the environment, and are checked before anything else happens. `DATABASE_URL` is required, and so is at least one of the four lists in the table below. A source with no list of boards is read only for those that [links people pasted](#boards-that-only-links-name) name, and Jobicy with no list of places is not read at all.

| Setting | What it holds |
| --- | --- |
| `DATABASE_URL` | the database, in the form `postgresql://user:password@host:port/database` (`postgres://` works too). It must reach PostgreSQL itself, not a pooler that shares connections between its clients, since [a run's locks](#how-a-run-ends-and-what-it-records) belong to its connection. The fetcher does not read `backend/.env`. |
| `GREENHOUSE_BOARDS` | Greenhouse boards: the last part of the address `boards.greenhouse.io/<token>` |
| `LEVER_BOARDS` | Lever boards: the last part of the address `jobs.lever.co/<token>` |
| `ASHBY_BOARDS` | Ashby boards: the last part of the address `jobs.ashbyhq.com/<token>` |
| `JOBICY_GEO` | the places to ask Jobicy for, by Jobicy's own names for them, such as `usa,canada`; [this answer of its API](https://jobicy.com/api/jobs?get=locations) lists them all |

A list is board tokens, or names of places, separated by commas, none of them twice. Each begins with a letter or a digit and has at most 100 characters.

- **A board's token** is letters, digits, `.`, `_` and `-`. Greenhouse and Ashby find a board by its token in any letter case, so the fetcher writes it in lower case, and two spellings are one board. Lever finds a board only by its token exactly as the address has it, so copy the capitals. A board whose address has a space, which Ashby allows, or another character cannot be named here yet.
- **A place's name** is lower-case letters, digits, `_` and `-`.

Lever keeps some companies on a European host, with addresses under `jobs.eu.lever.co`. The fetcher does not ask that host, so such a board fails: the answer is 404, and the board's row in `fetch_runs` has [the code `status`](#how-a-run-ends-and-what-it-records).

## Jobicy's feed

Jobicy lists other employers' remote jobs, all in one feed. It is one board here, named `jobicy`, whichever places `JOBICY_GEO` asks for, so a job listed for two of them is one posting. A place Jobicy does not know fails the whole feed, with the code `status` and 400.

The feed holds the last seven days of jobs, a hundred to a page. A run reads every page, then asks Jobicy about each open posting the feed did not list, a hundred at a time, and stores it all at once: a page or an answer that fails leaves everything as it was. It stops at a hundred pages, and stores nothing if there is another, with the code `too-many-pages`.

So a job is not closed because the feed no longer lists it. It is closed when:

- Jobicy answers that it is closed;
- the expiry the feed gave for it has passed, even if Jobicy has put the date off since;
- Jobicy answers that it does not know the job, at least three days after it last listed the job or said that it was open, and it gave the same answer in an earlier run that finished in those days. Jobicy asks that this answer not be taken for a closed job, so one such answer alone closes nothing, not even after days in which every run failed. A repeated one closes the job, since one that was deleted at Jobicy and has no expiry would otherwise stay open for ever.

A place taken out of `JOBICY_GEO` leaves its postings open until one of these closes them. With `JOBICY_GEO` left out, Jobicy is not asked at all, so of these only the expiry still closes anything: a posting whose expiry has not passed, or that has none, stays open.

A posting whose expiry has passed is closed at the end of every run that starts, whether or not that run read Jobicy, since the closing asks nobody. So it happens with `JOBICY_GEO` left out, when Jobicy fails, when its last start was less than an hour ago, while another run is reading its feed, and when the run is interrupted. It is logged, and writes no row in `fetch_runs`. A run that stops before it tries any board closes nothing, and every run stops there when the settings hold no list of boards at all.

Jobicy allows one start an hour. The start is recorded before anything is asked, so it counts even if the run is then killed. A run that comes sooner leaves Jobicy alone: it says so in the log with `outcome=skipped reason=too-soon`, writes no row in `fetch_runs`, and does not fail. This holds after a failed start too, so one that Jobicy refused is not repeated within the hour. Jobicy also asks not to be read at minute 00, which the fetcher leaves to whatever starts it, a schedule or a person.

Whatever shows one of these postings must name Jobicy beside it and link to the address stored with it.

## Boards that only links name

In the web app a person can paste the address of a job. The backend keeps which source, board and posting the address names in `pasted_links`, and the fetcher reads that table and never writes it. After the settings' own boards, a run looks up the live links, which are those that nobody has removed. It then reads each board that one of them names and the settings do not.

**How one is read.** Like any other: the whole board is stored, not only the job pasted. Boards never tried go first, then the one last tried longest ago, and one run reads at most 200. Past that the rest are left out, with a warning that says how many. They, and any the run had no time for, go first in the next one.

**Who sees it.** The backend shows and rates its postings only for the people whose links name the board. It tells such a board from one that the settings name by the table `settings_boards`, which the fetcher keeps:

- A run adds the boards of its settings before it reads any.
- Before it reads the linked ones, it takes out every board that a live link names and the settings do not. If it cannot, it reads no linked board, and the run fails. The new postings of such a board would otherwise be shown to people who never linked it.

**When its postings are closed.** Once the last link to a board is removed, no run reads it again, so the next run closes its open postings, for everyone. The same happens when a person deletes their data and their links go with it. The backend keeps in `left_boards` each board that those links named, with the day the last of the links went and not whose they were, and the fetcher reads each row there as one more removed link. The closing comes after the settings' boards and before any linked one. It is logged, and writes no row in `fetch_runs`.

**A board dropped from the settings** is not closed for that, since it may be a mistake. It keeps its postings, and its row in `settings_boards` until a live link names it.

The fetcher keeps no record of when the settings named a board. So when the last link to a board has gone, it looks in `fetch_runs` for a reading of that board made since, to tell whether the settings named it too. A reading that did not fail, and started more than a day after the last link went, means that they did. The board then stays open, however long ago its links went. This gets one case wrong: a board that the settings lose before there is such a reading, as within a day of its last link's going, has its postings closed. When that link went with a person's data, the day counts from the midnight, in UTC, that followed, the only time the backend keeps, so it is between one day and two. Putting the board's name back opens its postings again at the next run, with their ratings kept.

**What fails the run.** A linked board that fails, or that another run holds, does not: it is recorded, and logged as a warning. Anyone can paste a link to a board that will never answer, and whoever runs the fetcher cannot take that link away. A line of the log counts the linked boards read, failed and skipped. These do fail the run:

- The database fails.
- The run is interrupted before the last linked board is done.
- Another run holds a board whose postings are to be closed.
- The links themselves cannot be read. The settings' boards have been read by then, and nothing is closed on the links' account.

## Application forms

The last thing a run does is count how much writing each job's application form asks for, so that the web app can say which jobs are quick to apply to. Greenhouse alone publishes its forms, at a public address a job, so a job from another source has none read and its form stays unknown.

A form is stored as two counts in `posting_forms`, one row a posting, and no question is kept:

- **Written answers**: the required questions that a person has to write the answer to, in a box or in a file. One that also takes a choice does not count, and neither does one that asks for a name, a contact detail, an address, a link, a resume or a cover letter.
- **Long answers**: those of them that have a box of several lines, or that take a file, such as a writing sample or a case study.

The counts err high. The fetcher has a list of the English words that questions for a contact detail, a link, a resume or a cover letter are made of, small ones such as `your` among them. It passes over a question as one of these only when every word of it is in the list, so one in another language counts as a written answer. Two things can still make a count too low:

- a question made of words of that list alone that asks for writing all the same;
- an employer that takes applications on its own site, and asks for more there than its board's form does, which nothing here can see.

How the forms are read:

- A form is read once, and again only when the board says the job changed. So a change to what counts as a written answer comes with a database revision that empties `posting_forms`, or the forms already read keep the old counts. Jobs whose form was never asked for go first, those that have a rating before the others and the newest before the older. The rest follow, the one last asked for longest ago first, so that forms that fail every day cannot hold back the others.
- A run asks for at most 300 forms, one at a time and at most two a second, each with 30 seconds to be answered, as a board has, and a cap of 1 MiB on the answer. When there are many jobs already stored, the first runs each take about two and a half minutes longer, until every form has been read.
- An answer that cannot be counted, such as one with a kind of field the source's documentation does not name, or a job the source does not know, is stored as unknown. Any other failure is tried again the next day, and whatever was read before stays until then.
- A job of a board the settings no longer name stays open, and the web app still lists it for the people it was rated for, so its form is read too. Emptying `GREENHOUSE_BOARDS` therefore does not stop Greenhouse being asked for the forms of the jobs already stored.
- A source is asked for no more in a run after three failures in a row, or once it answers 403 or 429. One that was asked for no more boards in that run is asked for no form at all, but one refused board does not stop the forms.
- No form fails a run, and neither does running out of time while they are read: only the database does. Another run already reading forms leaves this one with none to read.

Each source whose forms are read has one line in the log, or one line says why no form was read:

```text
time=2026-11-07T12:19:31.000-05:00 level=INFO msg="forms read" source=greenhouse read=287 unknown=13 failed=0 left=1040
```

When the run's time ends with forms left, the line is a warning that ends with `reason=interrupted`. Without that, the forms left are past the 300, or their source is asked for no more in that run.

To stop reading forms, delete the line `Forms: c.Greenhouse,` from `internal/sources/sources.go`, and take `greenhouse` out of what `TestAsksOnlyGreenhouseForApplicationForms` expects, in `sources_test.go` beside it. What was read stays.

## Running it once by hand

With the database running and migrated, as [getting started](../docs/getting-started.md) sets it up, this reads Jobicy's feed once, from this folder. Do not start it at minute 00 of an hour: [Jobicy asks](#jobicys-feed) not to be read then, and nothing in the fetcher looks at the clock.

```sh
DATABASE_URL=postgresql://job_board:job_board@127.0.0.1:55432/job_board \
JOBICY_GEO=usa,canada \
go run ./cmd/fetcher
```

To read companies' boards too, or instead, set any of the other three [settings](#settings) beside it, such as `GREENHOUSE_BOARDS`, to the tokens of the boards you want. A token is the last part of a board's address, so open a company's list of jobs and take it from there.

**On a database that a schedule also fills, name every board that the schedule's settings name.** To a run, a board missing from its own settings is one that the settings have dropped. If a live link names that board, its postings are from then on shown and rated only for the people who linked it. If its last link went in the last few days, they may be closed for everyone. The next scheduled run puts both right, which can be a day later. [Boards that only links name](#boards-that-only-links-name) has the rules behind this.

A run reads in this order: the Greenhouse boards, Lever's, Ashby's, each list as given, then Jobicy's feed, then the boards only links name, and last the [application forms](#application-forms) that are due. It sends one request per board, and for Jobicy one per page or per hundred jobs asked about. Each has a 30-second limit and a 64 MiB cap on the answer. One line per board goes to standard error:

```text
time=2026-11-07T12:17:00.000-05:00 level=INFO msg="board fetched" source=greenhouse board=<token> outcome=succeeded seen=42 new=42 closed=0
```

Run it again while the board is unchanged and `new` is 0: nothing changes but when each posting was last seen. To see a row for each board that a run tried, and the ten newest open postings, newest published first, from the repository root (`person_id` is set on a job that somebody added themselves, which is theirs alone to see):

```sh
docker compose exec db psql -U job_board -d job_board \
  -c "SELECT source, board, outcome, failure, postings_seen, postings_new, postings_closed FROM fetch_runs ORDER BY id" \
  -c "SELECT source, board, title, first_published_at FROM postings
      WHERE closed_at IS NULL AND person_id IS NULL
      ORDER BY first_published_at DESC NULLS LAST, first_seen_at DESC, id DESC LIMIT 10"
```

## How a run ends, and what it records

What the program's exit code says:

| Code | When |
| --- | --- |
| 0 | every board the settings name succeeded, empty ones among them, or was left alone because its source was asked too recently |
| 1 | any of those boards failed, a board no link names any longer could not be closed, the links could not be read, the database failed, the run was interrupted, or it did not hold a lock that it released, as the end of this section explains |
| 2 | before any board was tried: the settings are refused, the database cannot be reached or refuses the connection, or it is not migrated |

`go run` does not pass the code on: it prints `exit status 2` and exits 1 itself. To see the code, build the program from this folder with `go build -o /tmp/fetcher ./cmd/fetcher` and run `/tmp/fetcher` with the same settings.

When the database refuses the connection, the log names it by its PostgreSQL condition code: `28P01` is a refused password, `3D000` no such database. One that gave no code did not answer, and is most likely not running.

Ctrl-C or `SIGTERM` stops a run. The board in hand is rolled back and recorded as `interrupted`, no other board is started, the postings that have expired are closed, and no form is read. If the database drops the connection, only the board in hand fails: the fetcher reconnects to record it and to go on with the next board.

When a board fails, its row in `fetch_runs` for that run holds one of these codes, and its line in the log adds a detail beside some of them:

| Code | What failed | What the log adds |
| --- | --- | --- |
| `request` | no answer, or it timed out | whether it timed out |
| `status` | an answer other than 200; a redirect is never followed, so a moved board's token must be corrected | the status answered |
| `too-large` | an answer of more than 64 MiB | |
| `decode` | the answer is not in the shape the source documents | |
| `invalid-posting` | a posting failed a check | its id and the field that failed, or its place in the list when the id is what failed |
| `too-many-pages` | Jobicy's feed went past a hundred pages | |
| `database` | the board could not be written | the PostgreSQL condition code |
| `interrupted` | the run was stopped while the board was fetched or written | |
| `locked` | another run holds the board | |

The log never holds a URL, a server's message or a posting's text, and `fetch_runs` keeps the code alone.

A row for Jobicy's feed is there from the start of the attempt, marked `interrupted` until it ends.

Two runs never fetch the same board at once: each run holds a lock on a board, in PostgreSQL, from before its fetch until its record is written. A board another run holds is not fetched: it is recorded as failed with the code `locked`, and logged as a warning. If the settings name it, it counts as a failure in the exit code, so a run that keeps finding its boards locked does not hide behind a clean exit.

The lock belongs to the run's connection, so `DATABASE_URL` must reach PostgreSQL itself and not a pooler that shares connections between its clients. A run that finds, as it releases a lock, that its connection did not hold it logs `lock not held at its release` and fails.

## Running it on a schedule

`cmd/fetcher-lambda` is the same run as an AWS Lambda function: [the same locks, records and log lines](#how-a-run-ends-and-what-it-records), for the same boards. From this folder, this builds the file Lambda starts, for its `provided.al2023` runtime on arm64; it goes alone into a zip archive:

```sh
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -tags lambda.norpc -o bootstrap ./cmd/fetcher-lambda
```

It differs from the command in five ways:

- **The database's address** is not in its environment. `DATABASE_URL_PARAMETER` names an encrypted Systems Manager parameter holding it. The function reads it once, when AWS starts a new copy of the function (a cold start), and keeps it in memory only. A copy serves many runs, so a changed address is used only from the next cold start. `GREENHOUSE_BOARDS`, `LEVER_BOARDS`, `ASHBY_BOARDS` and `JOBICY_GEO` are set as for the command.
- **The address must demand encryption**, with `sslmode=require`, `verify-ca` or `verify-full` in its query part; any other is refused, by the parameter's name. `require` encrypts without checking whose certificate the server shows. `verify-full&sslrootcert=system` checks it, for a database whose certificate a public authority signed.
- **The database ends a session that has gone silent.** The function adds the limits to the address: 15 minutes with nothing asked, one minute with nothing asked inside a transaction, and about a minute in which the other end answers no probe of the connection. A function that AWS stops or freezes may never close its connection, and could otherwise hold the lock on its board for hours.
- **It stops early.** Fifteen seconds before the function's time limit the run is told to stop, so the board in hand is rolled back and recorded as `interrupted` rather than cut off without a record.
- **A failed run fails the invocation**: a board of the settings that failed, a lock the run turned out not to hold, refused settings or an unreachable database, each with an error that holds no address and no password.

## Testing it

The tests need the database running (from the repository root, `docker compose up -d --wait db`) and [uv](https://docs.astral.sh/uv/). Each test package creates its own database, migrates it with the backend's migrations, and drops it at the end, so test runs never share one. They use `DATABASE_URL`'s server, or else the one in `backend/.env.example`.

No test talks to a source: each serves an invented board, or invented pages of one, from the `testdata/` in that source's package under `internal/`, from a local test server.

From this folder:

```sh
test -z "$(gofmt -l .)"
go vet ./...
go run honnef.co/go/tools/cmd/staticcheck@2026.2.2 ./...
go test -race ./...
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -tags lambda.norpc -o /dev/null ./cmd/fetcher-lambda
```

The last builds the Lambda function and keeps nothing, since nothing else compiles it for the machine it runs on. The fetcher's workflow runs all five.
