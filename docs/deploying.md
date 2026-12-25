# Deploying

This page puts a job board of your own on [Render](https://render.com/), a company that hosts web services and databases, and says how you invite people to it and remove them. It is for the person who will run it, and costs about $14.50 a month on Render. [What it costs](#what-it-costs) says what else is billed.

The web service runs from one container image. It serves the web app at `/` and the API under `/api`, from one address, so the web app never asks another site for anything but sign-in. [`render.yaml`](../render.yaml) describes that service and its database to Render, which builds the image from the [`Dockerfile`](../Dockerfile).

| What | Where it runs |
| --- | --- |
| The web app and the API | a web service on Render |
| The database | PostgreSQL 18 on Render, in the same region |
| Sign-in | [Clerk](https://clerk.com/), which keeps the accounts |

This does not start the fetcher or scoring, so no lead appears until you set those up too. Each is a command meant for a schedule, and [the scheduled functions](../infra/README.md) puts both on AWS once this is running. The database accepts encrypted connections from outside Render so that they can reach it.

## Before you start

1. **The Clerk application.** A development instance is enough to begin with, and it works on the address Render gives the service. A production instance needs a domain you own. Set sign-up to Invite-only and invite yourself, as under [Inviting people](#inviting-people). Then switch off **Allow users to delete their accounts**, in the part named User model of the [User & authentication](https://dashboard.clerk.com/~/user-authentication/user-and-authentication) page: someone who closed their own account would leave [all their data here](#removing-somebody). Invite the others once the service runs, since you have to send them its address.
2. **The encryption key.** Make it on your own machine:

   ```sh
   python3 -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'
   ```

   It seals each person's model key in the database. Keep a copy in a password manager and never change it: without it no saved key can be opened, and everyone has to enter theirs again.

## Creating it

1. Fork this repository on GitHub, then make three things right in the fork:

   - Render makes the service's address from `name` in `render.yaml`, which is `job-board`. Change it there for another address.
   - Open the Actions tab and turn workflows on. GitHub leaves them off in a fork, and Render deploys a push only once its checks have passed.
   - Commit there under the no-reply address GitHub gives you (Settings, then Emails). The public-content check fails on any other, and a failing check stops the deploy.

2. In the Render dashboard choose New, then Blueprint, and connect the repository.
3. Render asks for the values the blueprint names but does not hold:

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
6. Follow the link in the email that Clerk sent you, and make your account. Then open the address and sign in with the email you invited: the page says "Signed in" once the service has recognised you. Choose whose model to use, save your API key and start on your profile. The list of leads stays empty until the fetcher and scoring have run, which [the scheduled functions](../infra/README.md) sets up.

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
4. **Delete the data.** Run this on your own machine, in `backend/` of a copy of this repository, with [`uv`](https://docs.astral.sh/uv/) installed. The first line waits for you to paste the database's address and press Return. That is its external URL on Render, with [the ending that encrypts the connection](../infra/README.md#4-the-two-secrets). It is not shown, and does not reach your shell's history.

   ```sh
   read -rs DATABASE_URL && export DATABASE_URL
   uv run python -m job_board.deletion --person user_THEIR_ID
   unset DATABASE_URL
   ```

   It prints `person 12: data deleted`, with their own number. Write that number down and keep it for as long as you keep a backup from before that day: [putting one back](#putting-the-database-back-from-a-backup) needs it, and this line is in no log. If it prints anything else, [nothing was deleted](../backend/README.md#deleting-a-persons-data-by-hand).

**If the account is closed already** and nobody wrote the ID down, run `SELECT id, clerk_user_id, created_at FROM people` on the database. Theirs is the ID that is no longer under Users in Clerk. The number in `id` works in the command too.

## After the first deploy

**A push to `main`** that changes something the service is made of deploys once every check on it has passed. Every push to `main` runs the backend's, the web app's, the image's and the fetcher's checks, whatever it changed, so a push cannot ship what an earlier one broke. The fetcher's are among them because it writes to the tables that a deploy may change. If a commit's checks fail, its changes go out with the next commit that passes and is itself deployed.

**A migration**, a change to the database's tables, is applied while the old version still serves visitors, so it must suit both versions: add first, and remove in a later deploy. If it fails, the deploy stops and the old version stays up, with the tables as they were. One that has waited five seconds for a table something else is using fails too, because visitors' requests for that table wait behind it: the log says `LockNotAvailable`. End what holds the table, such as a transaction left open in a database tool, and deploy again.

If you run the scheduled functions on AWS, a migration must suit them too. They use the same database and change only when their own workflow is run. So remove or rename a column, change its type or make it required only after the web service and the functions have both been deployed without needing the old form.

**If your deployment has a bucket for resumes**, from when the service kept their files, empty it and delete it once this version is up and you are sure you will not go back to an earlier one, which needs the bucket and its settings. This version never reads it, and [a deletion does not reach it](personal-data.md#what-a-deletion-does-not-reach). Then turn off its access key, and remove the five `S3_` settings on the Environment page. The database still has the column that named each file, `object_key` in `resumes`: this version neither reads nor writes it, and a later one drops it.

**A value changed** in `render.yaml` is applied on the next push. The ones Render asked for are changed in its dashboard. A new `VITE_CLERK_PUBLISHABLE_KEY` takes effect only after a new build, since it is written into the pages.

**With a domain of your own**, add its address to `CLERK_AUTHORIZED_PARTIES`, separated by a comma.

**An address the service has answered at over https** cannot go back to plain http for a year. Every answer carries the header `Strict-Transport-Security`, which has a browser that visited use https alone for that address. Removing the header does not undo it. Only an answer over https with `max-age=0` in that header does.

## Putting the database back from a backup

A backup holds everyone who has deleted their data since it was made, with their model keys. Once the service or the scheduled functions use it, those keys rate postings again. So delete these people again first.

Render [puts back a moment you choose](https://render.com/docs/postgresql-backups) as a new database, beside the one you have, which leaves time for this. The steps rest on its pages as read on December 25, 2026, and have not been tried on a real account.

1. **Stop what uses the database.** Switch off the two schedules of the scheduled functions, [if you run them](../infra/README.md#taking-it-all-down), and suspend the web service, so that nobody deletes their data while you do the rest.
2. **Write down who has deleted their data.** Search the web service's log for `data deleted`, from the moment you will go back to until now. Each line gives a person's number. Add the numbers of those you deleted by the command since that moment. Do this first, because the log is only as old as Render keeps it: [7 days](https://render.com/docs/logging) on its smallest workspace plan. Someone whose line is gone cannot be found again.
3. **Restore the database**, and wait until Render says it is available.
4. **Delete those people from the new database**, before anything else uses it. Run the command as in [the steps above](#removing-somebody), with the new database's address, and `--person` with each number in turn. "Nobody here has that number" means that they came after the moment you went back to. Leave no number for later: new people are numbered on from where the backup stood, so it could soon be somebody else's.
5. **Point everything at the new database**: `DATABASE_URL` on the web service's Environment page, and [the functions' copy of the address](../infra/README.md#changing-a-secret). In `render.yaml`, put `sync: false` in place of the `fromDatabase` of `DATABASE_URL`, or the next sync returns the service to the old database.
6. **Start them again**: resume the web service, then switch the schedules on.

The old database still holds everything. Delete it once you are sure of the new one.

## Updating the base images

Nothing tells you when a base image gets a security update. `Dockerfile` and `backend/functions.Dockerfile` name each one by its digest, which stands for one exact build, so building again brings in nothing new. Look for a newer one once a month, and whenever you hear of a hole in Debian, Python or Node. From the root of the repository:

```sh
for image in node:24-trixie-slim python:3.14-slim-trixie public.ecr.aws/lambda/python:3.14-arm64; do
  echo "$image $(docker buildx imagetools inspect --format '{{.Manifest.Digest}}' "$image")"
done
grep -h '^FROM .*@' Dockerfile backend/functions.Dockerfile
```

The first three lines give the newest build of each image, and the lines after them give the builds in use. The image of uv is not in the first list, because uv only installs the libraries and is in neither finished image.

Where the two differ, put the new digest in the file. Change the tag beside it too when the version moved: `docker run --pull always --rm python:3.14-slim-trixie python --version` prints Python's, `docker run --pull always --rm node:24-trixie-slim node --version` prints Node's, and [AWS's list](https://gallery.ecr.aws/lambda/python) has the dated tag of its own image. The checks build both images from the commit and try them. Render then deploys the web service, and [the functions' workflow](../infra/README.md#deploying-a-change) has to be run for the other.

## What it costs

These are Render's prices as read on December 18, 2026, for the plans in `render.yaml`:

| What | Each month |
| --- | --- |
| Web service, half a processor and 512 MB | $7.00 |
| Database, 256 MB | $6.00 |
| 5 GB of database storage, at $0.30 each | $1.50 |
| **Total** | **$14.50** |

Render also has a free web service and a free database. The first sleeps after fifteen quiet minutes, and the second expires after thirty days, so neither suits this. Clerk bills for itself, [the scheduled functions](../infra/README.md#what-it-costs) by AWS, and each person's use of a model goes to their own key.
