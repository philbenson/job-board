# Deploying

This page puts a job board of your own on [Render](https://render.com/), a company that hosts web services and databases, and says how you invite people to it and remove them, and [how many it can serve](#what-takes-longer-as-it-grows). It is for the person who will run it. [Who bills for what](#who-bills-for-what) links to the prices of each company it uses.

The web service runs from one container image. It serves the web app at `/` and the API under `/api`, from one address, so the web app never asks another site for anything but sign-in. [`render.yaml`](../render.yaml) describes that service and its database to Render, which builds the image from the [`Dockerfile`](../Dockerfile).

| What | Where it runs |
| --- | --- |
| The web app and the API | a web service on Render |
| The database | PostgreSQL 18 on Render, in the same region |
| Sign-in | [Clerk](https://clerk.com/), which keeps the accounts |

None of these starts the fetcher, which collects postings from job boards, or scoring, which has a model rate them for each person. Until you set those up too, no posting is collected or rated. Each is a command meant for a schedule, and [the scheduled functions](../infra/README.md) puts both on AWS once the web service is running. The database accepts encrypted connections from outside Render so that they can reach it.

## Before you start

1. **The Clerk application.** A development instance is enough to begin with, and it works on the address Render gives the service. A production instance needs a domain you own. Set it up in this order:

   - On the [User & authentication](https://dashboard.clerk.com/~/user-authentication/user-and-authentication) page, let people sign in with Google and with **Email verification link**, and leave **Password** off. The web app's box for a person's [model key](what-it-does.md#the-model-key), their own API key from a model's company, is a password box, so a browser that had saved a password for this site could fill it with that.
   - On the same page, in the part named User model, switch off **Allow users to delete their accounts**: someone who closed their own account would leave [all their data here](#removing-somebody).
   - Set sign-up to Invite-only and invite yourself, as under [Inviting people](#inviting-people). Invite other people once the service runs, since you have to send them its address.
   - Find the API keys page. It holds the publishable key, the Frontend API URL and the JWT public key, which step 3 of [Creating it](#creating-it) asks for.
2. **The encryption key.** Make it on your own machine:

   <!-- not checked: it makes a key with Python alone, and names nothing of this repository -->
   ```sh
   python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
   ```

   It seals each person's model key in the database. Keep a copy in a password manager and never change it: without it no saved key can be opened, and everyone has to enter theirs again.

## Creating it

1. Fork this repository on GitHub, then make three things right in the fork:

   - Make every commit there under the no-reply address GitHub gives you (Settings, then Emails). The public-content check, which GitHub runs on every push to keep personal email addresses and phone numbers out of a public repository, fails on any other address. A failing check stops the deploy. Once in your clone, from the repository root, run `sh tools/install-hooks.sh`, and git refuses another address before the push makes it public. A commit already pushed under another address fails the check on every later push too, because the check reads the whole history. If it is the last commit, make it again under the no-reply address with `git commit --amend --reset-author --no-edit`, then push the branch over the old one with `git push --force-with-lease`.
   - Open the Actions tab and turn workflows on. GitHub leaves them off in a fork, and Render deploys a push only once its checks have passed.
   - Render makes the service's address from `name` in `render.yaml`, which is `job-board`. Change it there, in a commit, for another address.

2. In the Render dashboard choose New, then Blueprint, and connect the repository.
3. The blueprint is `render.yaml`. Render asks for the values that it names but does not hold:

   | Value | What to paste |
   | --- | --- |
   | `VITE_CLERK_PUBLISHABLE_KEY` | Clerk's publishable key. It is public: it goes into the pages. |
   | `CLERK_ISSUER` | Clerk's Frontend API URL, such as `https://your-app.clerk.accounts.dev` |
   | `CLERK_JWT_KEY` | Clerk's JWT public key, on its lines as copied, without quotes |
   | `CLERK_AUTHORIZED_PARTIES` | the service's own address, `https://<name>.onrender.com` |
   | `MODEL_KEY_ENCRYPTION_KEY` | the key you made above |

   One thing about this form has not been seen on a real account: whether it keeps the line breaks in `CLERK_JWT_KEY`. If the service will not start and its log names `CLERK_JWT_KEY`, paste the key again on the service's Environment page and deploy again.

4. Deploy. Render builds the image, runs `alembic upgrade head` against the new database, starts the service, and sends it visitors once `/api/health` answers.
5. Look at the address Render gave the service. If it added something to the name, put the real address in `CLERK_AUTHORIZED_PARTIES` and deploy again. While the two differ, the pages load but the service refuses everyone who signs in.
6. Follow the link in the email that Clerk sent you, and make your account. Then open the address and sign in with the email you invited: the page says "Signed in" once the service has recognised you. Choose whose model to use, save your API key and start on your profile. The list of leads holds only the jobs that you add yourself until the fetcher and scoring have run, which [the scheduled functions](../infra/README.md) sets up.

## Inviting people

Sign-up is by invitation, and the job board sends none itself. You send them from the Clerk dashboard, whose pages were as below on December 24, 2026.

1. Once, on the [Access mode](https://dashboard.clerk.com/~/user-authentication/access-mode) page, select Invite-only and save. Left at Open, anyone who finds the page can make an account.
2. For each person, make an invitation to their email address on the [Invitations](https://dashboard.clerk.com/~/users/invitations) page. It lasts a month unless you give it another expiration date, and you can revoke it on the same page.
3. Send the person the web app's address yourself. An invitation made in the dashboard cannot be given a page to lead to afterwards.

The person gets an email from Clerk with a link of their own, which opens Clerk's sign-up page with their email address already verified. Once they have an account, they open the web app and sign in. Someone who tries to sign up without an invitation is told they need one.

The first thing they need is an API key of their own from Anthropic, OpenAI or Google, which [pays for all that a model does for them](what-it-does.md#the-model-key). For a person with no key saved, the model key panel opens with the choice between the three, and the steps for getting a key of the one they choose.

## Removing somebody

A person deletes their own data with **Delete my data**, once they are signed in. Closing their account at Clerk deletes nothing here. Their data stays, they can no longer sign in to delete it, and postings go on being rated on their model key, which they pay for.

So when you remove somebody, or they ask you to delete their data, do all of this, in this order. Clerk's pages were as below on December 25, 2026.

1. **Copy their user ID**, which begins with `user_`, from their page under [Users](https://dashboard.clerk.com/~/users) in the Clerk dashboard. You need it in step 4, and their page goes with the account.
2. **Delete the user there.** This comes before the data, since a page they have open would otherwise make a row for them again at its next request.
3. **Wait at least 65 seconds.** A page can go on using the last token Clerk gave it, which [runs out after 60 seconds](https://clerk.com/docs/guides/how-clerk-works/overview) and cannot be called back. The service allows 5 more, for clocks that differ.
4. **Delete the data.** Run this on your own machine, from `backend/` in a copy of this repository, with [`uv`](https://docs.astral.sh/uv/) installed. Run the first line alone: it waits for you to paste the database's address and press Return. That is its external URL, from the Connect menu on the database's page on Render, with `?sslmode=verify-full&sslrootcert=system` at its end, in place of `?sslmode=require` if it ends in that. The ending encrypts the connection and checks that the server is the one the address names. The address is not shown, and does not reach your shell's history. `SSL_CERT_FILE` says which certificates to trust, since Python's PostgreSQL library finds none by itself.

   ```sh
   read -rs DATABASE_URL && export DATABASE_URL
   SSL_CERT_FILE="$(uv run python -m certifi)" uv run python -m job_board.deletion --person user_THEIR_ID
   unset DATABASE_URL
   ```

   It prints `person 12: data deleted`, with their own number. Write that number down with the day and the time, since this line is in no log and [a restored backup](#if-the-old-database-cannot-tell-you) may need it. If the command breaks off with an error, run it again: "nobody here has that number or sign-in id" then means that their data is gone.

**If the account is closed already** and nobody wrote the ID down, set `DATABASE_URL` with the first line of step 4. Then list everybody the database holds:

```sh
SSL_CERT_FILE="$(uv run python -m certifi)" uv run python -c 'import os, psycopg; print(*psycopg.connect(os.environ["DATABASE_URL"]).execute("SELECT id, clerk_user_id, created_at FROM people"), sep="\n")'
```

Each line has a number, a user ID and the day they first signed in. Theirs is the ID that is no longer under Users in Clerk. The number in `id` works in the command too.

## After the first deploy

**A push to `main`** that changes something the service is made of deploys once every check on it has passed. Every push to `main` runs the backend's, the web app's, the image's and the fetcher's checks, whatever it changed, so a push cannot ship what an earlier one broke. The fetcher's are among them because it writes to the tables that a deploy may change. If a commit's checks fail, its changes go out with the next commit that passes and is itself deployed.

**A migration**, a change to the database's tables, is applied while the old version still serves visitors, so it must suit both versions: add first, and remove in a later deploy. If it fails, the deploy stops and the old version stays up, with the tables as they were. The one exception is a migration that reads a whole table while the service goes on using it. It runs outside of a transaction, so if it fails, the migrations that the same deploy applied before it stay, and the next deploy goes on from there. Any migration that has waited five seconds for a table something else is using fails too, because visitors' requests for that table wait behind it: the log says `LockNotAvailable`. End what holds the table, such as a transaction left open in a database tool, and deploy again.

If you run the scheduled functions on AWS, a migration must suit them too. They use the same database and change only when their own workflow is run. So remove or rename a column, change its type or make it required only after the web service and the functions have both been deployed without needing the old form.

**A value changed** in `render.yaml` is applied on the next push. The ones Render asked for are changed in its dashboard. A new `VITE_CLERK_PUBLISHABLE_KEY` takes effect only after a new build, since it is written into the pages.

**With a domain of your own**, add its address to `CLERK_AUTHORIZED_PARTIES`, separated by a comma.

**An address the service has answered at over https** cannot go back to plain http for a year. Every answer carries the header `Strict-Transport-Security`, which has a browser that visited use https alone for that address. Removing the header does not undo it. Only an answer over https with `max-age=0` in that header does.

## What takes longer as it grows

Nothing limits how many leads or closed jobs a person can have, or how many people the service rates postings for. More of any makes a wait longer, and each wait is cut off somewhere:

| What grows | How long it takes | When it takes too long |
| --- | --- | --- |
| One person's leads | A page of them takes 1.2 seconds when they have 500 leads, 3.1 seconds with 9,600 and 4.7 seconds with 20,000, which was every open posting of the made-up data below. | After 15 seconds the page says that the leads could not be loaded. |
| One person's closed jobs | With 33,000 closed jobs, which is about a year of 100 ratings a day, a page of them takes about 10 seconds. That is twice what a page of the leads takes with 20,000 open. | After 15 seconds the page says "Could not search your leads. Try again." That is worked out to come with about 50,000 closed jobs, after a year and a half of 100 ratings a day. |
| People with a profile and a working key | It takes half a second for each, one after another, to find out whether they have a posting left to rate: 53 seconds for 100 people, most of whom had 2,500 ratings. Somebody with very many ratings, as one who has a rating of every open posting has, takes nearly twice as long. Dispatch, the [scheduled function](../infra/README.md#how-long-the-runs-take) that finds whom to rate postings for, does this every quarter of an hour. | Dispatch is stopped after 5 minutes. Worked out from these times, that is enough for about 550 people, or about 300 who all have very many ratings. With more, no rating is started, so nobody gets a new one. |

These were measured on December 30, 2026, on made-up data: 100,000 postings, of which 20,000 were open. The database had a tenth of a processor and 256 MB of memory, had already read what it needed from its disk, and was asked nothing else meanwhile. Each time is the quickest of several, and leaves out the way to the person's browser. The closed jobs were not measured on that database. On a faster computer, a page of 33,000 closed jobs took twice as long as a page of 20,000 open leads, so the table gives them about twice the 4.7 seconds that the leads took on the small database. Everything asked at the same moment shares the processor, the scheduled work and people's own requests alike. That was not measured. The waits for the leads and for the people grow with the postings stored too, and a board's posting is never deleted once it closes. Whether the wait for the closed jobs does was not measured.

## When a deploy is bad

What this says of Render rests on its pages as read on December 25, 2026, and has not been tried on a real account.

**A deploy that fails changes nothing for visitors.** If the build, the migration or the first [health check](https://render.com/docs/health-checks) fails, Render gives the deploy up and the version before it goes on serving.

**Where to look.** In the service's dashboard, the Deploys page has the log of each deploy, and the [Logs page](https://render.com/docs/logging) what the running service writes, kept for seven days on Render's smallest plan. Render can email you when a deploy fails or the running service stops answering: see that failure notices are on, under [Integrations, then Notifications](https://render.com/docs/notifications). A fault that leaves the service answering, such as a broken sign-in, sends no notice.

**First, see whether a migration came.** One did if `backend/migrations/versions/` has a new file since the version you would go back to. Look at every version after that one, not only the bad one. The Deploys page names the commit of each, and this, run from the repository root, lists the new files:

```sh
git diff --name-only <the good commit> <the bad commit> -- backend/migrations/versions/
```

**If no migration came**, [roll back](https://render.com/docs/rollbacks): on the Deploys page, choose Rollback beside the last good deploy. The smallest plan keeps five builds before the live one. Then push the fix to `main`.

**If one came**, do not roll back: the rollback would fail, and the bad version would stay live. The older version runs `alembic upgrade head` again before it starts, and does not know the newer migration, so its log says `Can't locate revision identified by`. Push a commit to `main` instead that takes the change back, but keeps the migration's file and what `models.py` says of the tables.

**Go back no further than the migration `e83d5a16c7b4`** once anybody has added a job of their own, neither with the web service nor with the scheduled functions. A version from before it does not know that such a job belongs to one person, and would answer another person about it by its number.

**If a setting was wrong**, correct it on the service's Environment page before the next deploy. A rollback runs with the settings its version had when it was deployed, but does not change the saved ones, and the next deploy uses those.

**After any rollback, turn automatic deploys on again.** A rollback turns them off, even one that failed. Once the fix is on `main` and its checks have passed, set Auto-Deploy to After CI Checks Pass in the service's Settings. If the fix does not start, choose Manual Deploy on the Deploys page, then Deploy latest commit.

**Neither a rollback nor a commit that takes the change back puts the database back.** The older code then works with the newer tables, which is one more reason for a migration to suit both versions, and with whatever the bad version wrote. If that did harm, there are the backups.

## Putting the database back from a backup

A backup holds everyone who has deleted their data since it was made, with their model keys. Once anything uses it, those keys rate postings again, so these steps delete the same people from it first. The steps rest on the pages of Render and AWS as read on December 25, 2026, and have not been tried on a real account.

Render [restores a moment you choose](https://render.com/docs/postgresql-backups) as a new database, beside the old one. The old one shows who has gone since. **If it no longer answers, or has itself lost people** it should still hold, begin with [the other way to find them](#if-the-old-database-cannot-tell-you).

1. **Stop what uses the database.** If you run the scheduled functions, [stop them](../infra/README.md#stopping-it-for-a-while) and wait the fifteen minutes that a run under way can last. Then suspend the web service.
2. **Restore the database** with its settings copied, and wait until Render says it is available.
3. **Find who has deleted their data since.** From `backend/`, as in [the steps above](#removing-somebody), run these two lines one at a time. The first waits for the old database's address, and the second for the new one's. Give each address the ending `?sslmode=verify-full&sslrootcert=system`, in place of `?sslmode=require` if it ends in that:

   ```sh
   read -rs OLD_DATABASE_URL && export OLD_DATABASE_URL
   read -rs DATABASE_URL && export DATABASE_URL
   ```

   Then this prints the number of each person who is in the new database and not in the old one:

   ```sh
   export SSL_CERT_FILE="$(uv run python -m certifi)"
   uv run python - <<'END'
   import os, psycopg

   def people(address):
       with psycopg.connect(os.environ[address]) as connection:
           return {number for (number,) in connection.execute("SELECT id FROM people")}

   print(*sorted(people("DATABASE_URL") - people("OLD_DATABASE_URL")))
   END
   ```

4. **Delete each of them from the new database.** Run the first line once for each number, and the second when you are done.

   ```sh
   uv run python -m job_board.deletion --person 12
   unset DATABASE_URL OLD_DATABASE_URL SSL_CERT_FILE
   ```

5. **Point everything at the new database.** In `render.yaml`, put its name in place of `job-board-db`, both under `databases` and in `fromDatabase`, and push that to `main`. Render then [applies the file to the database of that name](https://render.com/docs/blueprint-spec). Before you go on, see on the web service's Environment page that `DATABASE_URL` is the new one's. Then change [the functions' copy of the address](../infra/README.md#changing-a-secret).
6. **Start the web service and the functions again.** Resume the web service, choose **Deploy latest commit** under Manual Deploy, and wait until that deploy is live: only a deploy brings the restored tables up to date. Then [start the functions](../infra/README.md#stopping-it-for-a-while).

The old database still holds everything. Delete it once you are sure of the new one.

### If the old database cannot tell you

Do this before step 1, since the log of a suspended service may be out of reach. Search the web service's log for `data deleted`, from the moment you will go back to until now. Each line gives a person's number. Add the numbers that you wrote down since that moment, when you [deleted somebody's data](#removing-somebody) yourself.

In step 3, run only the lines that set `DATABASE_URL` and `SSL_CERT_FILE`. In step 4, delete the people you found here. "Nobody here has that number" then means that they came after the moment you went back to. Leave no number for later: new people are numbered on from where the backup stood, so it could soon be somebody else's.

The log is only as old as Render keeps it: [7 days](https://render.com/docs/logging) on its smallest workspace plan. Someone whose line is gone cannot be found this way.

## Updating the base images

Nothing tells you when a base image gets a security update. `Dockerfile` and `backend/functions.Dockerfile` name each one by its digest, which stands for one exact build, so building again brings in nothing new. Look for a newer one once a month, and whenever you hear of a hole in Debian, Python or Node. From the repository root:

```sh
for image in node:24-trixie-slim python:3.14-slim-trixie public.ecr.aws/lambda/python:3.14-arm64; do
  echo "$image $(docker buildx imagetools inspect --format '{{.Manifest.Digest}}' "$image")"
done
grep -h '^FROM .*@' Dockerfile backend/functions.Dockerfile
```

The first three lines give the newest build of each image, and the lines after them give the builds in use. The image of uv is not in the first list, because uv only installs the libraries and is in neither finished image.

Where the two differ, put the new digest in the file. Change the tag beside it too when the version moved: `docker run --pull always --rm python:3.14-slim-trixie python --version` prints Python's, `docker run --pull always --rm node:24-trixie-slim node --version` prints Node's, and [AWS's list](https://gallery.ecr.aws/lambda/python) has the dated tag of its own image. The checks build two images from the commit, the web service's and the functions', and try them. Render then deploys the web service, and [the functions' workflow](../infra/README.md#deploying-a-change) has to be run for the functions.

## Coming from a version that kept resume files

An earlier version of the service kept the files of resumes in a storage bucket. If your deployment has one, empty it and delete it once this version is up and you are sure you will not go back to an earlier one, which needs the bucket and its settings. This version never reads it, and [a deletion does not reach it](personal-data.md#what-a-deletion-does-not-reach). Then turn off its access key, and remove the five `S3_` settings on the Environment page. The database still has the column that named each file, `object_key` in `resumes`: this version neither reads nor writes it, and a later one drops it.

## Who bills for what

| What | Who bills for it | Prices |
| --- | --- | --- |
| The web service, the database and the database's storage | Render, for the plans and the size in `render.yaml` | [Render's prices](https://render.com/pricing) |
| Sign-in | Clerk | [Clerk's prices](https://clerk.com/pricing) |
| The scheduled functions, if you run them | AWS | [the price page of each service they use](../infra/README.md#what-aws-bills-for) |
| What a model does for a person | the company their own key is with, which bills them and not you | [the model key panel](what-it-does.md#the-model-key) says about what each choice costs |
