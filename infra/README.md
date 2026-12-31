# The scheduled functions on AWS

job-board collects postings from companies' job boards, and has a language model score how well they fit a person. Three pieces of it run on a schedule instead of in the web service: reading the job boards once a day, finding who has postings waiting for a score, and scoring those postings. This folder describes the AWS side of that in Terraform, and a workflow a person starts deploys it.

Nothing here is needed to run job-board on your own machine. The web service, the front end and the database live elsewhere, as [deploying it](../docs/deploying.md) says; the functions only need an address for the database.

<!-- not checked: a drawing of what runs on AWS, which names no file or folder -->
```
 once a day                        every 15 minutes
 EventBridge schedule              EventBridge schedule
       |                                  |
       v                                  v
   fetcher                            dispatch
 (Go, zip file)                 (Python, container image)
       |                             |          |
       | saves postings              | who has  | one message
       |                             | postings | per person
       v                             | waiting? v
   PostgreSQL  <---------------------+     scoring queue --- fails three times ---> dead-letter queue
       ^                                        |
       | saves scores                           | one person at a time, at most two at once
       +----------------- scoring <-------------+
                  (the same container image)
                          |
                          v
      Anthropic, OpenAI or Google, on that person's own key

 Any failure, any message in the dead-letter queue, any message that has waited
 six hours, or silence ---> an email to you
```

If an alarm has just emailed you, go to [When an alarm comes](#when-an-alarm-comes). To set all this up, go to [Setting it up](#setting-it-up), and after each merge to [Deploying a change](#deploying-a-change). To pause or remove it, go to [Stopping it for a while](#stopping-it-for-a-while) or [Taking it all down](#taking-it-all-down).

## What each part is for

There are two Terraform folders, because the deployment needs some things to exist before it can run.

**`bootstrap/`** is applied by hand, once, from your machine:

| Part | Why it is there |
|---|---|
| A monthly budget | Emails you at 50, 80 and 100 percent of 5 dollars spent, and when the month is forecast to pass it. It warns; it stops nothing. |
| An alarm topic | The address the alarms go to. It is set here, from your machine, so it never appears in the public workflow log. |
| A private bucket | Holds what Terraform knows about the deployment, with every older version, and a lock so two deployments cannot run together. |
| An image repository | Holds the last ten container images. It has to exist before the functions that run from it. |
| A deploy role | What the workflow becomes inside AWS. GitHub signs a token for each run and AWS checks it, so there is no AWS key to store or leak. Only this repository, on `main`, in the `aws` environment, is trusted. |
| A limit on roles | The most that any role the workflow creates can do, whatever the workflow asks for. |

**`app/`** is applied by the workflow: the three functions, their two schedules, the queue and its dead-letter queue, seven alarms, the functions' logs (kept for 30 days), and one role for each function and schedule. Each role can do only its own work, and only the scoring function can read the key that opens people's [model keys](../docs/what-it-does.md#the-model-key).

**Nothing in either folder holds a secret.** The two secrets are stored in AWS by you, with a command each. Terraform knows their names and never their values. The lists of boards to read do reach Terraform. They open nothing, and [are secrets on GitHub for another reason](#5-github).

**No failed schedule is retried.** The next start is the retry. Scoring is tried three times by its queue, and then set aside.

## What AWS bills for

AWS bills the account that the functions run in. What a model does is not part of that: each person's scoring is paid by their own key.

| What | Prices |
|---|---|
| The functions: how often they start, how long they run and how much memory they have | [Lambda](https://aws.amazon.com/lambda/pricing/) |
| The two schedules | [EventBridge](https://aws.amazon.com/eventbridge/pricing/) |
| The queues, which Lambda asks for work all day, empty or not | [SQS](https://aws.amazon.com/sqs/pricing/) |
| The stored images | [Elastic Container Registry](https://aws.amazon.com/ecr/pricing/) |
| The alarms and the logs | [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) |
| The alarms' emails | [SNS](https://aws.amazon.com/sns/pricing/) |
| The two secrets, and the key that encrypts them | [Systems Manager](https://aws.amazon.com/systems-manager/pricing/) and [Key Management Service](https://aws.amazon.com/kms/pricing/) |
| Terraform's bucket | [S3](https://aws.amazon.com/s3/pricing/) |
| Traffic out of AWS, to the database and the job boards | [EC2](https://aws.amazon.com/ec2/pricing/on-demand/), under data transfer |
| The budget | [AWS Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) |

The budget only warns. What holds back a function that runs away is the limits below.

### How long the runs take

| Function | Starts | Is stopped after |
|---|---|---|
| Fetcher | once a day | 15 minutes |
| Dispatch | every fifteen minutes | 5 minutes |
| Scoring | for each person in the queue, at most two at once | 15 minutes |

**The fetcher** reads the job boards, then at most 300 application forms, half a second or more apart. That many take at least two and a half minutes. Only the first runs have so many to read, and the runs after an update that has every form read again. The others read only the forms of new and changed jobs.

**Scoring** rates at most 25 postings in a batch, and one rating can take about four minutes. A batch stops when it has no time left for another rating, so slow ratings are spread over more batches.

**Dispatch** queues each person who has a working model key, a target title and a posting left to rate, before the scoring function applies their search and their title filters. So a person with postings left, but none that passes both, is still queued each quarter of an hour, for a short scoring run that never calls the model. A person who has reached the limit of 100 ratings in 24 hours is queued in the same way, until there is room again. A person whose profile changed in the last half hour is left out, and dispatch says in its log how many it held back so. It also leaves out one whose profile it cannot read, and then [its run fails](#deploying-a-change).

It asks the database about one person after another, and queues them only once it has asked about everybody. A run that is stopped after its 5 minutes has therefore queued nobody. [What takes longer as it grows](../docs/deploying.md#what-takes-longer-as-it-grows) says how many people fit in that time.

## Setting it up

You need the web service running, as [deploying it](../docs/deploying.md) sets it up. You also need an AWS account, [Terraform](https://developer.hashicorp.com/terraform/install) 1.17.3 or a later 1.17, and the [AWS command line](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html), version 2.32.0 or newer, for its `aws login`. Step 2 asks one question of [GitHub's command line](https://cli.github.com/), `gh`, signed in, and step 4 runs a check with [uv](https://docs.astral.sh/uv/). The database must already be on its newest migration and reachable from the internet over an encrypted connection.

Run the commands from this folder, `infra/`. They use `us-east-1`. For another region, change it everywhere it appears.

**A warning about new accounts.** An account on AWS's free plan closes by itself six months after it was opened, or when its credits run out, and everything in it goes. [Change to the paid plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) before then to keep the deployment.

### 1. Sign in

Turn on multi-factor sign-in for the account. Then sign in from the command line, with credentials that expire:

<!-- not checked: every name in it is Amazon's -->
```sh
aws login
export AWS_REGION=us-east-1
aws sts get-caller-identity     # prints the account you are about to change
```

If Terraform later says it finds no credentials, hand it the same ones: `eval "$(aws configure export-credentials --format env)"`.

### 2. The budget, before anything that could cost money

First ask GitHub how it names the repository that will deploy, with your own account's name and the repository's in place of `OWNER/REPOSITORY`:

<!-- not checked: the address is GitHub's, and the repository is the reader's own -->
```sh
gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub --jq .sub_claim_prefix
```

It prints one line that starts with `repo:`. AWS will let that repository deploy, and no other. Put the line in a file that git ignores, together with your own email address, then create the budget alone:

```sh
cd bootstrap
cat > terraform.tfvars <<'END'
aws_region            = "us-east-1"
alarm_email           = "owner@example.com"
github_subject_prefix = "repo:OWNER@NUMBER/REPOSITORY@NUMBER"
END
terraform init
terraform apply -target=aws_budgets_budget.monthly
```

Terraform shows what it will create and waits for a `yes`. Its warning that the plan is incomplete is expected here. To be warned about another amount, add a line such as `monthly_budget_dollars = 10`.

A budget is a smoke alarm and not a fuse. AWS works the spending out up to three times a day, so an email can come half a day after the money went. The budget counts spending that a new account's credits pay for, so you see it before the credits run out.

### 3. The rest of bootstrap

In the same terminal, create everything else, and keep a copy of what Terraform knows and of what you told it:

```sh
terraform apply
aws s3 cp terraform.tfstate "s3://$(terraform output -raw state_bucket)/bootstrap/terraform.tfstate"
aws s3 cp terraform.tfvars "s3://$(terraform output -raw state_bucket)/bootstrap/terraform.tfvars"
terraform output
cd ..
```

**Follow the link in the email AWS sends you.** No alarm reaches you until you do.

`bootstrap` keeps its state in a file on your machine, because the bucket did not exist when it started. Copy both files again after each later change here. [On another machine](#on-another-machine) says how to use the copies.

If `terraform apply` stops because an identity provider for `token.actions.githubusercontent.com` already exists, the account has one from another project. Adopt it, from `infra/bootstrap/`, with `terraform import aws_iam_openid_connect_provider.github arn:aws:iam::ACCOUNT:oidc-provider/token.actions.githubusercontent.com`, with the account's number for `ACCOUNT`, then run `terraform apply` again. Remember that both projects now share it.

### 4. The two secrets

The two secrets are the database's address and the key that opens people's saved model keys. Each has a command below that stores it, and waits for you to paste the value and press Return. The value is not shown, and it does not reach your shell's history.

The database's address. Copy it from the Connect menu on the database's page on Render, and make it right in three ways before you paste it:

- **The external one, not the internal one**, which works only inside Render.
- **The direct one, not the pooled one** on port 6432. The locks that keep two runs off one person or one board belong to the connection that took them, and a pooler can send one run's statements over several. Two runs could then work at once, or a lock could stay held and keep every later run out.
- **With this ending:** `postgresql://user:password@host:port/database?sslmode=verify-full&sslrootcert=system`. If it already ends in `?sslmode=require`, replace that ending instead of adding to it. The new ending encrypts the connection and also checks that the server is the one the address names. `sslmode=require` encrypts without that check, so the password could go to a server pretending to be the database. The functions refuse an address that does not demand an encrypted connection.

```sh
read -rs VALUE && printf %s "$VALUE" | aws ssm put-parameter --type SecureString \
  --name /job-board/database-url --value file:///dev/stdin; unset VALUE
```

The key that opens people's model keys. **It must be exactly the web service's `MODEL_KEY_ENCRYPTION_KEY`**: copy it from the web service's settings, and do not make a new one.

```sh
read -rs VALUE && printf %s "$VALUE" | aws ssm put-parameter --type SecureString \
  --name /job-board/model-key-encryption-key --value file:///dev/stdin; unset VALUE
```

Check that both are there, without showing them:

```sh
aws ssm get-parameters --names /job-board/database-url /job-board/model-key-encryption-key \
  --query 'Parameters[].[Name,Type]' --output text
```

Check also that the database takes the two limits the functions ask of it, which end a session whose function has gone and free the locks it held. This asks for the database's address once more, with the same ending:

```sh
read -rs VALUE && printf %s "$VALUE" | SSL_CERT_FILE="$(uv run --project ../backend python -m certifi)" \
  uv run --project ../backend python -c '
import sys, psycopg
from job_board.functions.database import SILENCE
with psycopg.connect(sys.stdin.read(), options=SILENCE) as connection:
    for limit in ("idle_session_timeout", "idle_in_transaction_session_timeout"):
        print(limit, *connection.execute(f"SHOW {limit}").fetchone())
'; unset VALUE
```

It should print `15min` for the first and `1min` for the second. A `0` means that something between you and the database dropped the limit, so a function that is cut off could keep its lock for hours.

### 5. GitHub

In the repository's settings, under **Environments**, create one named `aws`. Limit it to the `main` branch, and add yourself as a required reviewer if every deployment should wait for your approval. The approval comes before the deployment starts, so before it shows its plan. Whoever can deploy chooses the code that reads the two secrets, so guard that approval as you would the secrets.

Then, under **Secrets and variables**, **Actions**, set the variables and the secrets below. Set them for the repository and not for the `aws` environment, since the workflow looks at them before it asks for an approval. In place of that page you can use `gh variable set NAME` and `gh secret set NAME`, which ask for the value.

These go on the **Variables** tab:

| Variable | Value |
|---|---|
| `AWS_DEPLOY_ROLE_ARN` | `deploy_role_arn` from the output of step 3 |
| `AWS_REGION` | `us-east-1` |
| `TERRAFORM_STATE_BUCKET` | `state_bucket` from the output of step 3 |
| `JOBICY_GEO` | The places to ask Jobicy's feed of remote jobs for, by Jobicy's own names for them in lower case, such as `usa,canada`. Leave it out to leave Jobicy unread. |
| `SCHEDULE_TIME_ZONE` | Only if you want another than UTC: the [name of the time zone](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones), such as `America/New_York`. The fetcher starts at 09:17 in the morning there, and not on the hour, because Jobicy asks not to be read then. Dispatch stays in UTC and starts every fifteen minutes. |

In a public repository, anyone can read these in the workflow's log, together with each deployment's plan, except the fetcher's settings in it. The AWS account's number is part of `AWS_DEPLOY_ROLE_ARN` and `TERRAFORM_STATE_BUCKET`; AWS does not count it as a secret.

The lists of boards go on the **Secrets** tab. They open nothing, but as variables they would show in that log which companies you follow:

| Secret | Value |
|---|---|
| `GREENHOUSE_BOARDS` | The boards to read on Greenhouse, each by [the last part of its address](../fetcher/README.md#settings) |
| `LEVER_BOARDS` | The boards to read on Lever, each by [the last part of its address](../fetcher/README.md#settings), with the capitals it has there |
| `ASHBY_BOARDS` | The boards to read on Ashby, each by [the last part of its address](../fetcher/README.md#settings) |

Separate the boards of a list by commas with no spaces. Each is in letters, digits, `.`, `_` and `-`, and begins with a letter or a digit. Name each board once: on Greenhouse and Ashby, `Acme` and `acme` are the same one, and the fetcher does not start with both. Set at least one of these lists or `JOBICY_GEO`, and leave the others out. People can paste links to jobs into the web app, and each run also reads the boards that those links name, on Greenhouse, Lever or Ashby.

GitHub never shows a secret again, so keep a copy of each list: adding one board means setting the whole list anew. And the names are hidden from the workflow's log alone. They can still be read in the fetcher's settings on AWS, in Terraform's state, and in the fetcher's own log on AWS, which names each board in every run. The people you [invite to the web app](../docs/deploying.md#inviting-people) see these companies' jobs too.

### 6. Deploy

Open the repository's **Actions** page, choose **deploy to AWS**, and run it on `main`. Or:

```sh
gh workflow run deploy-aws.yml --ref main
```

It builds the fetcher and the image from that commit, pushes the image, shows the plan, and applies that same plan. If the environment has a required reviewer, the run first waits for your approval.

The plan shows the fetcher's settings as `(sensitive value)`, since they hold the lists of boards. So it says that they change and not how, and nothing warns you that one list is missing when another is set. This prints them as they were deployed:

```sh
aws lambda get-function-configuration --function-name job-board-fetcher --query Environment.Variables
```

The run is green when it worked. If a step fails, its log says why. Mend the cause and start the workflow again, which is safe on the same commit.

### 7. Start the fetcher once

The fetcher's schedule comes round once a day, at 09:17, so start it by hand to have postings today. Do not start it at minute 00 of an hour, when Jobicy asks not to be read:

```sh
aws lambda invoke --function-name job-board-fetcher --invocation-type Event /dev/null
```

It prints `"StatusCode": 202`, which says that the run was asked for. A few minutes later the fetcher's log has a line with `board fetched` for each board, which says how many jobs it saw:

```sh
aws logs tail /aws/lambda/job-board-fetcher --since 30m
```

At the next quarter of an hour, dispatch queues each person who has a working model key and a target title, and whose profile has gone half an hour without a change. Some minutes after that, the web app shows them their first ratings, of at most 25 open postings for each run of scoring.

Two emails come soon after the first deployment, saying that the fetcher and dispatch have been silent. They are right: neither has run yet. Dispatch's alarm clears once its first quarter of an hour has come round, and the fetcher's within an hour or two of your starting it by hand, since AWS looks at an alarm that covers more than a day only once an hour.

## Deploying a change

Merge the change to `main`, and wait for the web service to be deployed before you run the workflow **deploy to AWS** again, as in [step 6](#6-deploy). Below, "the workflow" alone means that one. The web service's deployment is what brings the database to its newest migration, and the workflow does not look whether that has happened. Two things must be true first:

1. On the repository's **Actions** page, the newest run on `main` of each of **main**, **infrastructure**, **blueprint** and **public check** has finished and passed. The run named **main** holds the backend's, the web app's, the image's and the fetcher's checks. A run named **samples check** is about the commands on the repository's pages, and stops no deployment.
2. On the service's **Deploys** page at Render, the live commit is the newest one on `main`, or nothing that Render deploys has changed since it. This lists what has changed. Compare it with the paths under `buildFilter` in `render.yaml`:

   <!-- not checked: it names only a commit and a branch -->
   ```sh
   git fetch origin && git diff --name-only LIVE_COMMIT origin/main
   ```

If the first is true and Render still has not deployed a change it should have, choose **Manual Deploy**, then **Deploy latest commit**, and wait until it is live.

Do not start the workflow sooner. The functions could run new code on old tables, and the workflow's own run counts as a check on the commit, so a failed one can stop Render from deploying it.

A change that removes or renames a column, changes its type or makes it required goes the other way round, in two changes. First deploy code that no longer needs the old form, to the web service and then to the functions. Only then merge the migration. A rename is an addition and then a removal: add the new column first, in the ordinary order, and remove the old one this way.

Run the workflow as well after a change to the backend code that scoring uses, such as the title and place rules or what a profile may hold. The web service takes such a change by itself and the functions do not. Until you run it, the web app's [preview of a change to the ruled out words](../docs/what-it-does.md#title-filters) follows the new rules while scoring follows the old ones, and a person whose profile holds an answer the old code does not accept is not scored. Their number is in the logs of dispatch and scoring, as `profile unreadable, not scored`. Each run of dispatch then fails, once it has queued everyone else, so its errors alarm rings.

If you forget, an issue in this repository says so. Once a day the workflow **functions behind** compares `main` with the last deployment that succeeded. When a change to the functions has waited for more than a day, it opens one issue, *The functions on AWS are behind main*. The first look after you deploy closes it, even if more has been merged since. It compares files, so a repository variable or secret that you changed and have not deployed goes unnoticed.

GitHub keeps a run of a workflow for 90 days. When the last deployment is older than that, an issue opened then says that no deployment succeeded in the last 90 days, and counts what changed on `main` in that time. It cannot say which commit the functions run. It then closes only when you deploy. If `main` was moved back or its history was written again after a deployment, the issue says so at the next look, without waiting a day.

GitHub switches the daily look off when a public repository has had no activity for 60 days, and leaves it off in a new fork. To turn it on, choose **functions behind** on the **Actions** page, then **Enable workflow**. A run of it that fails could not look, and says nothing about the functions. Run it again from its own page, since it counts as a check on the commit too.

Nothing here deploys by itself. Running the workflow twice on `main`'s newest commit is safe. It refuses any older one: running an old run again would put the functions back to that run's code. To go back, revert the change on `main` and deploy that in the same way, but keep the file of any migration that has already run: without it the web service's next deployment fails.

A change in `bootstrap/` is applied by you, from your machine, with `terraform apply` in that folder. That includes any new permission the deploy role needs: the workflow cannot widen its own role.

If a run was killed halfway, the next one may say the state is locked. Make sure no other run is going, then use the `ID` it prints under *Lock Info*: `terraform force-unlock ID` in `app/`, after the `terraform init` shown under *Taking it all down*.

## Looking for security holes in the functions' image

AWS scans each image once, when it is pushed, and tells nobody what it found. It does not look again by itself, so a hole made public later is found only if you ask. Do that once a month, when you [look for newer base images](../docs/deploying.md#updating-the-base-images). This scans the image in use again and lists what it found:

```sh
IMAGE=$(aws lambda get-function --function-name job-board-scoring --query Code.ImageUri --output text)
aws ecr start-image-scan --repository-name job-board-functions --image-id "imageTag=${IMAGE##*:}"
aws ecr wait image-scan-complete --repository-name job-board-functions --image-id "imageTag=${IMAGE##*:}"
aws ecr describe-image-scan-findings --repository-name job-board-functions --image-id "imageTag=${IMAGE##*:}" \
  --query 'imageScanFindings.findings[].[severity,name,uri]' --output text
```

AWS scans an image at most once in 24 hours. If it refuses the second command for that reason, the last one shows the result of the scan before. No output from the last command means that nothing was found. The scan covers the packages of the system and not Python's libraries. A newer base image is what mends most of what it finds.

## Changing a secret

Store the new value with the command that stored the secret in [step 4](#4-the-two-secrets), and add `--overwrite` to its `aws ssm put-parameter`. A function reads its secrets when a fresh copy of it starts, and keeps them while that copy lives, so make every copy fresh:

```sh
for name in fetcher dispatch scoring; do
  aws lambda update-function-configuration --function-name "job-board-$name" \
    --description "Secrets changed on $(date +%F)" --query LastUpdateStatus --output text
done
```

The next deployment puts the descriptions back.

**The database's address.** Render does not change a password in place. Instead you [add a new user](https://render.com/docs/postgresql-credentials), which becomes the default one, and delete the old one:

1. On the database's page on Render, under **Credential Rotation**, add a new default credential.
2. Sync the blueprint on Render. The web service's `DATABASE_URL` comes from it, and takes the new user only then. See on the service's Environment page that it did, and that the service is live with it.
3. Store the new external address here, with the ending of [step 4](#4-the-two-secrets), and make every copy fresh as above.
4. Delete the old user, once the web service and the functions both connect as the new one. Until then the old password still opens the database.

Render's page was read on 25 December 2026, and these steps have not been tried on a real account.

**The key that opens people's model keys lives in two places, here and in the web service, and the two must match.** Replacing it makes every saved model key unreadable, for good: each person has to enter theirs again. Do it only when the key may have leaked. Change the web service first, then this copy straight after. Until both match, scoring skips each person whose key was saved under the other one, with a warning in its log and no alarm. It fails, and so raises an alarm, only when it can open nobody's saved key. So read the scoring log after changing the key:

```sh
aws logs tail /aws/lambda/job-board-scoring --since 1h \
  --filter-pattern '"not-sealed-with-this-service-key"'
```

Each line it prints names a person by number. Somebody who has not entered their key again since the change belongs there, and stays there until they do. If it names somebody who has, the two places still differ.

## After a deployment nobody meant

Replacing the secrets is not enough. Whoever ran that deployment could also have changed who may take a role, or made a role or a function of their own, and it would read the new secrets too. So in this order:

1. Close the way in: take back the access that was used, and put `main` right with a new commit. An image is never built twice for one commit, so deploying an old commit could start an image they made for it.
2. List the roles and the functions:

   ```sh
   aws iam list-roles --path-prefix /job-board/ --query 'Roles[].[RoleName,CreateDate]' --output text
   aws lambda list-functions --query 'Functions[].[FunctionName,Role]' --output text
   ```

   The roles should be `job-board-fetcher`, `job-board-dispatch`, `job-board-scoring`, `job-board-fetcher-schedule` and `job-board-dispatch-schedule`, and the functions the first three of those names. Delete any other role, and any other function that uses a role of this project, in the AWS console.
3. Deploy the new commit. Terraform puts back what it manages, such as who may take each role.
4. Only now replace both secrets, as under [Changing a secret](#changing-a-secret). For the database that means a new user and the old one deleted, not only a new copy of the address here.
5. Tell each person to replace their model key with the company it is from, then to enter the new one. Such a deployment could have read every key saved here, and a key that was read works until it is withdrawn there.

Terraform does not see what was added beside its own work, such as a second policy on one of its roles. If you cannot tell what was changed, remove everything in `app/` with the first step of *Taking it all down*, delete whatever of this project the two lists still show, and deploy again before replacing the secrets.

## When an alarm comes

| The alarm's name | What happened | Where to look |
|---|---|---|
| `job-board-fetcher-errors`, `job-board-dispatch-errors`, `job-board-scoring-errors` | A run failed or ran out of time. For the fetcher, one board that could not be read is enough, and for dispatch, one profile. | That function's log, and for the fetcher [each error in it](#when-the-fetcher-fails) |
| `job-board-fetcher-silent`, `job-board-dispatch-silent` | The function has not run for a day and a half, or for an hour. | Its schedule: switched off, deleted, or no longer allowed to start the function |
| `job-board-scoring-dead-letter-not-empty` | Scoring gave up on a message after three tries. | The scoring function's log, then the queue |
| `job-board-scoring-overdue` | Somebody has waited more than six hours to be scored. Scoring is no longer started, or has more to do than it can keep up with. | The scoring function's log. If it has no new lines, the function's queue connection: switched off, or its role no longer allowed to read the queue |

Read the last hours of a log:

```sh
aws logs tail /aws/lambda/job-board-scoring --since 6h
```

A line with `not held at its release` in a function's log means that the stored address is probably the pooled one. Store the direct one, as in [step 4](#4-the-two-secrets) and with `--overwrite`, and [make every copy fresh](#changing-a-secret).

See which alarms are ringing now:

```sh
aws cloudwatch describe-alarms --alarm-name-prefix job-board- --state-value ALARM \
  --query 'MetricAlarms[].[AlarmName,StateReason]' --output text
```

An alarm emails once when it starts ringing, and not again until it has cleared and rung anew. The three errors alarms look back over an hour, so each clears an hour after the start of the last run that failed.

No alarm says that the runs found nothing to rate. A day with no new job in anybody's search looks the same as a fault that nobody has thought of. If people say that no new leads come, look at what each run of the last day did:

```sh
aws logs tail /aws/lambda/job-board-scoring --since 1d --filter-pattern rated
```

### When the fetcher fails

One board from your lists that cannot be read fails the whole run, though every other board was still read. A company that has closed its board does this every day, and each day's email is the same as the last. It would also be the same if the database had refused everything. So do not assume that today's email has yesterday's cause. List each error of the last day:

```sh
aws logs filter-log-events --log-group-name /aws/lambda/job-board-fetcher \
  --start-time "$(( ($(date +%s) - 86400) * 1000 ))" \
  --filter-pattern '?"level=ERROR" ?"failure=locked" ?"errorMessage" ?"Task timed out"' \
  --query 'events[].message' --output text
```

A line that names a `board` is about that board alone, unless its `failure` is about the database. If the same board fails for some days, look at the company's own page of jobs. Then take the board out of its list in [step 5](#5-github), or put the right name there, and [deploy again](#deploying-a-change), so that the next email means something new.

### When scoring fails

The error in its log gives the number of the person whose rating stopped, and the reason. Nothing in it is of the person or of their key.

| The reason | What it means |
|---|---|
| `blocked-401`, `blocked-402` or `blocked-403` | The refusal is not in the words of the company the key is with. Something in front of its API turned this service away. Nobody's key is at fault and none is marked, so wait: the next run asks again. If `blocked-402` goes on for one person's Google key alone, their credit is probably used up, and Google said so in a word that this service does not know. |
| `refused-…`, with the company's own code after it | The company refused two postings with no answer between them, so more than one posting is wrong. Compare what the scoring sends with the company's current API. Both postings wait a day, and the next run asks about others. |
| `billing-or-country` | Google refused a key whose project has no billing, or it does not serve the country the function runs in. The panel that holds a person's key tells them both possible causes. If the keys of several people are refused so, it is the country. |
| `country-refused` | The company does not serve the place that the functions run in. It refuses everybody whose key is with that company, and waiting does not mend it. Each of these people has to save a key of another company instead. |
| `model-not-found` | The company no longer serves the model that this service asks it for. Nobody's key is at fault and none is marked. Everybody whose key is with that company goes unrated until you change `MODEL` in its module under `backend/src/job_board/providers/`, and deploy both the web service and the functions. |
| `unreadable-reply` | The company answered in a form that the Python library this service asks it with cannot read, and nothing readable came after it. If it goes on, look for a newer version of that library. |
| `unusable-replies` | The first five replies of a batch were read, and none held a rating. [What to do](#when-no-reply-holds-a-rating) cannot wait. |
| `unopenable` | The person's saved key is damaged, and this service cannot open it. Every run for them fails until they save their key again. The panel that holds their key does not say so: they read it only when they ask for something that a model writes. So tell them. [The list of everybody](../docs/deploying.md#removing-somebody) has the user ID that goes with the number in the log. |
| `connection-error` | The company's API could not be reached, and the run had rated nothing before that. The next run asks again. If it goes on, see what the company says of its API's state. |
| `lost-the-lock` | The run lost the connection to the database that keeps other runs off this person, so it stopped. The next run asks again. If it goes on, see that the stored address is [the direct one](#4-the-two-secrets). |
| `unexpected: …`, with the kind of error | Something that nobody foresaw. If the person's next run rates postings, the fault was probably one posting's, and that one waits a day. If their runs go on failing so, [the fault is not one posting's](#when-every-run-fails-for-something-unexpected). |

### When no reply holds a rating

The model's first five replies held no rating, so the run stopped. Each later run for that person asks about five other postings, and stops in the same way. The person pays for the replies, and those postings are never asked about again. So:

1. See whom it happens to. Each run has a line here that names the person by number, and says how many postings were rated and how many replies held no rating:

   ```sh
   aws logs tail /aws/lambda/job-board-scoring --since 1d --filter-pattern rated
   ```

   - **One person, while others were rated.** The model answers as it should, so what fails is in what is sent for that person: their profile. Stop nothing. The limit of 100 postings in any 24 hours holds what this can cost them. Find what in the profile does it and mend it, then do step 4 for that person alone.
   - **Several people, or nobody was rated.** The model has probably changed how it answers, or an update here has changed how a reply is read. Everybody is paying for it, so do each step below.
2. Have the scoring function leave the queue alone, by the two commands of [Stopping it for a while](#stopping-it-for-a-while).
3. Find what changed and mend it.
4. Delete the empty answers, which are the rows that the service's database keeps of replies with no rating, from when the fault began. Their postings can then be rated:

   ```sql
   WITH deleted AS (
     DELETE FROM scores
     WHERE outcome = 'unreadable' AND scored_at >= '2026-01-31 14:15+00'
     RETURNING person_id, posting_id, scored_at
   )
   INSERT INTO unrated_requests (person_id, posting_id, reason, posting_waits, asked_at)
   SELECT person_id, posting_id, 'empty answer deleted', false, scored_at FROM deleted;
   ```

   The time is when the first run that failed started: its `START` line in the log has it, in UTC, which `+00` says here. For one person alone, add `AND person_id = 12`, with their number, after the time.

   The second half of the statement keeps the count. Those replies were paid for, so they still count toward each person's limit of the day.
5. [Deploy](#deploying-a-change). That has the function read the queue again.

A batch of fewer than five postings never stops for this reason, so a person with little left to rate does not ring the alarm.

### When every run fails for something unexpected

A posting that scoring fails on in a way nobody foresaw waits a day, and counts toward the person's limit of 100 postings in 24 hours. So one odd posting cannot keep the others from being rated. When the fault is not one posting's, though, each run may put one more posting off and rate none. Once the person's 100 are used, the runs have nothing left to ask, and the alarm goes quiet with the fault still there.

1. Find the fault and mend it. The log gives only the kind of the error, since its text could quote a key.
2. [Deploy](#deploying-a-change) the functions.
3. If you do not want to wait a day for the postings that the fault put off, delete their rows in `unrated_requests` from the service's database, from when the fault began. Those rows make a posting wait, and count it toward the 100:

   ```sql
   DELETE FROM unrated_requests
   WHERE reason LIKE 'unexpected: %' AND asked_at >= '2026-01-31 14:15+00';
   ```

   The time is when the first run that failed started, in UTC, as for [empty answers](#when-no-reply-holds-a-rating). The next runs ask about those postings again. The company may have billed some of the requests that this takes out of the count, so a person can pay for more than 100 that day.

### A company's board that lists nothing

No alarm rings when a board answers with no jobs at all. A company with nothing open answers that way, and so does one that has moved to another source and left its old board behind. The fetcher cannot tell the two apart. It closes the board's jobs, and the run succeeds. If the board lists them again, the next run reopens them.

Its log has a warning for each such board. This shows those that had jobs to close in the last thirty days, which is as long as the log is kept:

```sh
aws logs filter-log-events --log-group-name /aws/lambda/job-board-fetcher \
  --filter-pattern '"outcome=empty" -"closed=0"' \
  --query 'events[].message' --output text
```

For each board it names, look at the company's own page of jobs. If the company has moved, change the lists of boards in [step 5](#5-github) and deploy again.

### Emptying the dead-letter queue

A message that fails is hidden for 90 minutes before each new try, so it arrives here some hours after its first failure. It holds only a person's number, `{"person_id": 12}`. A person whose scoring keeps failing is queued again every fifteen minutes, so one cause can leave many messages.

Look at what is there. This hides what it shows for thirty seconds and deletes nothing:

```sh
QUEUE=$(aws sqs get-queue-url --queue-name job-board-scoring-dead-letter --query QueueUrl --output text)
aws sqs receive-message --queue-url "$QUEUE" --max-number-of-messages 10 --visibility-timeout 30 \
  --query 'Messages[].Body'
```

Find the cause in the log and mend it. Then delete the messages:

<!-- not checked: QUEUE is set in the sample above, and the rest is Amazon's -->
```sh
aws sqs purge-queue --queue-url "$QUEUE"
```

Nobody loses a score by this: dispatch queues everyone who still has a posting left to rate, once their profile has gone half an hour without a change. To try the old messages again instead, move them back:

<!-- not checked: QUEUE is set two samples above, and the rest is Amazon's -->
```sh
aws sqs start-message-move-task --source-arn "$(aws sqs get-queue-attributes --queue-url "$QUEUE" \
  --attribute-names QueueArn --query Attributes.QueueArn --output text)"
```

Left alone, a message is deleted fourteen days after it was first queued.

## On another machine

`bootstrap` works only where its two files are: `terraform.tfstate`, which lists what exists, and `terraform.tfvars`, which holds your answers. If you change machine or lose the folder, bring back the copies that step 3 made. [Sign in](#1-sign-in), then, from this folder:

```sh
cd bootstrap
bucket="job-board-terraform-state-$(aws sts get-caller-identity --query Account --output text)"
aws s3 cp "s3://$bucket/bootstrap/terraform.tfstate" .
aws s3 cp "s3://$bucket/bootstrap/terraform.tfvars" .
terraform init
terraform plan
```

The plan must say that nothing changes. If it wants to create everything, the first file is missing, so do not apply it. If it wants to change who may deploy, the budget or an address, compare `terraform.tfvars` with [step 2](#2-the-budget-before-anything-that-could-cost-money).

## Stopping it for a while

Switch off the two schedules in the AWS console, under **EventBridge**, **Schedules**. Scoring goes on with the people already queued until you have its function leave the queue alone too:

```sh
QUEUE_READER=$(aws lambda list-event-source-mappings --function-name job-board-scoring \
  --query 'EventSourceMappings[0].UUID' --output text)
aws lambda update-event-source-mapping --uuid "$QUEUE_READER" --no-enabled --query State --output text
```

A run under way can last fifteen minutes more. The silence alarms then ring, as they should, and so does the overdue alarm if anybody was still queued.

To start it again, run the last command with `--enabled` in place of `--no-enabled`, and switch the schedules on. The next deployment does both too, so deploy nothing while it has to stay stopped, even if an issue says that the functions are behind.

## Taking it all down

To remove it for good, work backwards, from this folder:

```sh
# 1. The functions, schedules, queues, alarms, logs and their roles.
#    The values only satisfy Terraform's checks: nothing is built from them.
cd app
terraform init -backend-config="bucket=$(terraform -chdir=../bootstrap output -raw state_bucket)" \
  -backend-config="region=us-east-1"
terraform destroy -var aws_region=us-east-1 -var image_tag="$(git rev-parse HEAD)" \
  -var fetcher_package=versions.tf -var greenhouse_boards=none
cd ..

# 2. The two secrets, which Terraform never knew.
aws ssm delete-parameters --names /job-board/database-url /job-board/model-key-encryption-key

# 3. The image repository, with its images.
aws ecr delete-repository --repository-name job-board-functions --force
```

Terraform refuses to delete a bucket that still holds something, and the one that holds its state keeps every old version of it. Empty it in the AWS console, with the bucket's **Empty** button, and then remove the rest:

```sh
cd bootstrap
terraform destroy
```

That removes the budget too. The last days' spending can still arrive on the bill afterwards. Finally, delete the `aws` environment, the variables and the secrets on GitHub. Until `AWS_DEPLOY_ROLE_ARN` is gone, the workflow **functions behind** goes on asking for a deployment. If its issue is open, close it yourself.

## Working on these files

No AWS account is needed. The tests put a stand-in in place of AWS, and `infrastructure.yml` runs the same checks on every push that touches this folder, or one of the files outside it that the tests read. From `infra/`:

```sh
terraform fmt -check -recursive
for root in bootstrap app; do
  terraform -chdir=$root init -backend=false
  terraform -chdir=$root validate
  terraform -chdir=$root test
done
tflint --init
tflint --recursive --config "$PWD/.tflint.hcl"
```

The last two need [tflint](https://github.com/terraform-linters/tflint); the workflow that checks these files runs version 0.66.0.

The stand-in accepts anything that is well formed. It cannot tell that AWS would refuse a permission, a quota or an image, so the first deployment of a change is what proves it.

To move to a new version of the AWS provider, change it in both `versions.tf` files. Then run two commands in each of the two folders: `terraform init -upgrade`, and `terraform providers lock -platform=linux_amd64 -platform=linux_arm64 -platform=darwin_arm64`. The second records in `.terraform.lock.hcl` the provider's checksums for each kind of machine that runs Terraform here.
