# The posting fetcher

A Go command that reads job postings from [Greenhouse](https://www.greenhouse.com/) job boards into PostgreSQL, once, and exits. A scheduler runs it; it keeps no state of its own between runs.

For each board it is given, it asks Greenhouse's public Job Board API once for every posting with its description, checks every posting, and then stores the whole board in one transaction:

- a posting it has not seen before is added;
- a posting it has seen is brought up to date, and marked as seen;
- a posting that the board no longer lists is closed, and reopened if it comes back.

A board is stored whole or not at all: if the request fails, the answer is not the feed, or any one posting fails a check, nothing on that board changes. A NUL character, which PostgreSQL cannot store, is dropped from a posting's text rather than failing the posting. One board failing never stops the next. Every attempt, successful or not, is recorded in the `fetch_runs` table with what it counted, or a short code saying what failed.

The tables belong to the backend's Alembic migrations; the fetcher never creates or changes one, so migrate the database first. It checks both tables exist before it tries any board, and stops if they do not.

## Settings

Both come from the environment, and are checked before anything else happens:

| Setting | What it holds |
| --- | --- |
| `DATABASE_URL` | the database, in the form `postgresql://user:password@host:port/database` (`postgres://` works too). The fetcher does not read `backend/.env`. |
| `GREENHOUSE_BOARDS` | the boards to read: board tokens separated by commas, each lower-case letters, digits, `_` and `-`, at most 100 characters. A board's token is the last part of its address, `boards.greenhouse.io/<token>`. |

## Running it once by hand

With the database running and migrated (see the [root README](../README.md)), from this folder:

```sh
DATABASE_URL=postgresql://job_board:job_board@127.0.0.1:55432/job_board \
GREENHOUSE_BOARDS=<token>,<another token> \
go run ./cmd/fetcher
```

It sends one request per board to Greenhouse, with a 30-second limit and a 64 MiB cap on the answer, and logs one line per board to standard error:

```text
time=2026-11-07T12:00:00.000-05:00 level=INFO msg="board fetched" board=<token> outcome=succeeded seen=42 new=42 closed=0
```

Run it again while the board is unchanged and `new` is 0: nothing changes but when each posting was last seen. To see a run row for each attempt and the ten newest open postings, newest published first, from the repository root:

```sh
docker compose exec db psql -U job_board -d job_board \
  -c "SELECT board, outcome, failure, postings_seen, postings_new, postings_closed FROM fetch_runs ORDER BY id" \
  -c "SELECT board, title, first_published_at FROM postings WHERE closed_at IS NULL
      ORDER BY first_published_at DESC NULLS LAST, first_seen_at DESC, id DESC LIMIT 10"
```

It exits 0 when every board succeeded, 1 when any board failed, and 2 when the settings are refused, the database cannot be reached or refuses the connection, or it is not migrated, before any board is tried. A server that answered is named by its PostgreSQL condition code (`28P01` a refused password, `3D000` no such database); one that did not is most likely not running. Ctrl-C or `SIGTERM` stops it: the board in hand is rolled back and recorded as `interrupted`, and no other board is started. If the database drops the connection, only the board in hand fails: the fetcher reconnects to record it and to go on with the next board.

A failed run's code is one of `request` (no answer, or it timed out), `status` (an answer other than 200; a redirect is never followed, so a moved board's token must be corrected), `too-large`, `decode` (not the feed's JSON), `invalid-posting`, `database`, `interrupted` (stopped while the board was fetched or written) and `locked`. The log line adds a detail beside some codes: the status the board answered for `status`, the posting's id and the field that failed its check for `invalid-posting`, the PostgreSQL condition code for `database`, and whether a `request` timed out. It never logs a URL, a server's message or a posting's text, and `fetch_runs` keeps the code alone.

Two runs never fetch the same board at once: each run holds a lock on a board, in PostgreSQL, from before its fetch until its record is written. A board another run holds is not fetched; it is recorded as failed with the code `locked`, logged as a warning, and counts as a failure in the exit status, so a run that keeps finding its boards locked shows in `fetch_runs` rather than behind a clean exit.

## Running it on a schedule

`cmd/fetcher-lambda` is the same run as an AWS Lambda function: the same boards, locks, records and log lines. From this folder, this builds the file Lambda starts, for its `provided.al2023` runtime on arm64; it goes alone into a zip archive:

```sh
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -tags lambda.norpc -o bootstrap ./cmd/fetcher-lambda
```

It differs from the command in four ways:

- **The database's address** is not in its environment. `DATABASE_URL_PARAMETER` names an encrypted Systems Manager parameter holding it, which the function reads once per cold start and keeps in memory only, so a changed address is used from the next cold start. `GREENHOUSE_BOARDS` is set as for the command.
- **The address must demand encryption**, with `sslmode=require`, `verify-ca` or `verify-full` in its query part; any other is refused, by the parameter's name. `require` encrypts without checking whose certificate the server shows. `verify-full&sslrootcert=system` checks it, for a database whose certificate a public authority signed.
- **It stops early.** Ten seconds before the function's time limit the run is told to stop, so the board in hand is rolled back and recorded as `interrupted` rather than cut off without a record.
- **Any failure fails the invocation**: a board that failed, refused settings or an unreachable database, each with an error that holds no address and no password.

## Testing it

The tests need the database running (`docker compose up -d --wait db` from the repository root) and [uv](https://docs.astral.sh/uv/). Each test package creates its own database, migrates it with the backend's migrations, and drops it at the end, so test runs never share one. They use `DATABASE_URL`'s server, or else the one in `backend/.env.example`.

No test talks to Greenhouse: each serves an invented board, `internal/greenhouse/testdata/board.json`, from a local test server.

```sh
test -z "$(gofmt -l .)"
go vet ./...
go run honnef.co/go/tools/cmd/staticcheck@2026.2.2 ./...
go test -race ./...
```
