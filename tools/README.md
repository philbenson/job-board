# Repository tools

This folder holds three tools:

- [the public-content check](#the-public-content-check), which keeps private details out of this public repository. Read its section before you commit: the check stops a commit or a push only once you have [turned its hooks on](#the-git-hooks);
- [the notice about the scheduled functions](#the-notice-about-the-scheduled-functions), which a workflow runs once a day;
- [the check of the samples](#the-check-of-the-samples), which finds commands on the pages that name something no longer in the code.

The tests of all three run with one command, from the repository root:

```sh
python3 -m unittest discover -s tools/tests
```

## The public-content check

This repository is public. `public_check.py` keeps three things out of it:

- the name of a private repository, in any spelling within one line: any case, hyphens, underscores, dots, spaces, inside a path, or run together. The script holds only SHA-256 hashes of the name, never the name itself;
- email addresses, except documentation domains (`example.com`, `example.org`, `example.net` and their subdomains), GitHub's no-reply addresses (`…@users.noreply.github.com`), `noreply@github.com` and `git@github.com`. A URL with a user and password has the same shape as an address, so test and deployment URLs use `example.com` hosts. An address may have accented letters, before its `@` and after it;
- phone numbers: North American numbers whose area code and exchange start with 2 to 9, and `+` followed by 10 to 15 digits. The parts of a North American number are separated by a dot, a slash, a space or a dash, the no-break ones of word processors and web pages included. Three limits or sizes of three, three and four digits, joined by slashes or dashes, look the same and are refused: put spaces around each one, as in `250 / 500 / 1000`. Numbers in the fictional range `555-0100` to `555-0199` are allowed, so test data uses those.

It looks at:

- the contents of every text file, and the path of every file;
- commit messages, comment lines included, since git keeps them for `git commit -m` and `-F`. In a message written in an editor, what stands below the line that `git commit --verbose` puts above its diff is left out;
- commit authors and committers;
- branch and tag names;
- what an annotated tag says: the name it was made under, its tagger and its message.

A file with a NUL byte in its first 8 KB is skipped as binary; its path is still checked. A text file that is not UTF-8 is read all the same: each character that cannot be read is replaced, and the rest is checked.

It leaves out two things on purpose:

- an address with a hyphen straight after its ending, and a number that touches a letter or another digit. Hashes, versions and unfinished addresses look the same. A digit after an address and an underscore beside a number hide nothing, so a number after `resume_` in a file's name is found;
- the copy of a tag inside a merge. When a signed tag is merged, git keeps the tag's text, with its tagger's name and address, in the merge commit's `mergetag` header, and the check never reads that header.

Its output can end up in a public CI log, so a finding never repeats what it found. Each finding prints a location, a rule and a redacted form: an email as `j***@g***`, a phone number as its last two digits, the private name not at all. A path holding a finding is printed with that part masked. The last line counts the files, commits, ref names, findings and binary files skipped.

It needs only Python 3.9 or newer and its standard library, since the git hooks run whatever `python3` is on the `PATH`.

### Running it

From the repository root, though the script works from any folder:

```sh
python3 tools/public_check.py --tracked
python3 tools/public_check.py --history
python3 tools/public_check.py --refs
```

Each run takes one mode:

| Mode | What it reads | Who runs it |
| --- | --- | --- |
| `--tracked` | every tracked file and its path | you, and the workflow |
| `--history` | every commit reachable from `HEAD`: message, author, committer, and every path and file version it reaches | you, and the workflow |
| `--refs` | every branch, tag and remote ref name, and what each annotated tag says | you, and the workflow |
| `--staged` | what the next commit would add | the pre-commit hook |
| `--message-file`, then a file's path | a commit message | the commit-msg hook |
| `--pushed`, then a remote's name | what a push sends, with git's ref lines on standard input | the pre-push hook |

`--history` reads each file version once, however many commits share it, so a file added in one commit and deleted in the next is still read. `--pushed` reads only what the remote is not known to have:

- commits not reachable from the remote's tracking refs, or from the commit the remote ref points at;
- the name of each ref being pushed;
- what each annotated tag among them says.

A deletion sends nothing and is skipped.

It exits 0 when clean, 1 with findings, and 2 when it could not run (no mode, an unreadable message file, a malformed line on standard input, not inside a git repository, `--history` in a shallow copy, which holds only part of the history).

The workflow `.github/workflows/public-check.yml` runs the tests, `--tracked`, `--history` and `--refs` on every push.

### Its tests

They build throwaway git repositories in a temporary folder, with git's user and system configuration ignored and `example.com` identities, and never run `git commit`. Every positive case is assembled from pieces at run time, so the test file passes the check itself.

### The git hooks

`.githooks/pre-commit` runs the check with `--staged`, `.githooks/commit-msg` with `--message-file`, and `.githooks/pre-push` with `--pushed`. The pre-push hook is what catches a commit identity, such as a personal `user.email` in a fresh clone, before it is published.

Git does not turn on a repository's hooks by itself, so a fresh clone checks nothing until you run this in it, once:

```sh
sh tools/install-hooks.sh
```

It answers with a line that begins `git hooks now run from`. When a hook refuses, nothing has left your machine. Take the detail out of the file or the message, and commit again. If it refuses a commit's `author` or `committer`, set `git config user.email` to the no-reply address GitHub gives you. Then make the commits again under it: `git commit --amend --reset-author --no-edit` does the last one.

## The notice about the scheduled functions

The web service deploys each change to `main` by itself. The [scheduled functions](../infra/README.md#deploying-a-change) take it only when a person runs the workflow **deploy to AWS**. `functions_behind.py` keeps one issue open in this repository while a change to them has waited for more than a day. The workflow `.github/workflows/functions-behind.yml` runs it once a day, and only where the repository variable `AWS_DEPLOY_ROLE_ARN` is set.

It compares `main` with the commit of the last deployment that succeeded, over the files that the functions are made of: `MADE_OF` in the script names them, and `LEFT_OUT` what lies among them and is in no function, such as the tests and the pages. Then:

| What it finds | What it does |
| --- | --- |
| GitHub lists no deployment that succeeded, and `main` is less than 90 days old, which is as long as GitHub keeps a run | nothing: no deployment has succeeded yet |
| GitHub lists none, and `main` is older than that | compares `main` with itself as it was 90 days ago, as said below |
| the deployed commit is no longer in `main`'s history | opens the issue at once, unless it is open already |
| no file differs | closes its issue, if one is open |
| files differ, and the oldest change to them was merged less than a day ago | closes its issue, if one is open |
| files differ, and the oldest change to them was merged more than a day ago | opens the issue, unless it is open already |

So after a deployment the issue closes even when newer changes are waiting. GitHub sends no message about an issue that stays open, so the next change that waits too long needs a new one.

GitHub keeps a run of a public repository for 90 days at most, and `RUNS_KEPT_DAYS` in the script holds that number. When no run is listed and `main` is older than that, no deployment succeeded in the last 90 days, and which commit the functions run is not known here. The script then compares `main` with `main` as it stood 90 days ago, by the last three rows of the table, but closes nothing: the change that an open issue tells of may be older still. The issue it opens says that no deployment succeeded in those days, and names no commit that the functions run. If you have GitHub keep this repository's runs for less time, under **Settings**, **Actions**, **General**, the issue can say 90 days when fewer have passed since a deployment succeeded.

It knows its own issue by the title and by who opened it, so an issue of the same title that somebody else opened is left alone. An open issue is never rewritten: it says what was true when it was opened. If you close it while the functions are still behind, the next look opens another.

Anyone can read the issue and the workflow's log. The issue holds at most two short commit hashes, how many files differ in each of the places in `MADE_OF`, and how to start the deployment. It names no address, account, role, setting or person, and a test holds it to that.

It exits 0 when it could look, whatever it found, and 2 when it could not. It refuses to run outside GitHub Actions, where it would open the issue under your own name. To have it look now, start **functions behind** from the Actions page.

Its tests never ask GitHub anything. They put a stand-in in place of `github`, the one function that reaches it.

## The check of the samples

The pages give commands to copy, and a page does not change by itself when a file or an option is renamed. `samples_check.py` reads every sample, which is a block of code on a tracked page, and every command inside a line of text. It looks up names in them that this repository makes: files and folders, modules and their options, npm scripts, settings, Docker's services and arguments, names on AWS in an `aws` command, names in Terraform, the tables, columns and codes in SQL, the versions that the workflows use, and the message, the fields or the counts of a printed line. One that is gone fails, with its page and line and where it was looked for.

From the repository root:

```sh
python3 tools/samples_check.py
```

When you write a sample:

- **Say where it starts**, in words above it, in the same section or in one that holds that section: "from `backend/`", "from this folder", "from the repository root" or "in the same terminal", which is where the sample before it ended. The nearest of these counts, and a path is looked up from there alone.
- **Label it** `sh`, `bash`, `shell` or `console` for commands, `sql` for a query, and `text` for printed lines. With no label, it is read as a drawing of folders. Where lines of commands start with `$ `, the other lines are taken for what was printed, and are not read.
- **Mark one that names nothing of this repository**, or it fails. The mark goes right above the sample, and gives the reason: `<!-- not checked: every name in it is Amazon's -->`. GitHub does not show it. One above a sample that can be looked up fails too.
- **Teach the script** a command that is right and fails, or that it does not know, with a test. A setting that another program reads goes in its list `THEIRS`.

It runs no sample, so it cannot tell that a command works, prints what the page says, or comes in the right order. Nor does it look at:

- options of other programs, and names from AWS, GitHub, Clerk or Render;
- a program that it does not know, and what is given to it;
- the value of most options, or an option alone in a line of text;
- words that a log is searched for, values in a printed line, and versions of base images;
- the words around a sample, and one that is only indented;
- where a name is found: a comment, or another thing's name, will do.

It needs only Python 3.9 or newer. It exits 0 when nothing failed, 1 when something did, and 2 when it could not run. The workflow `.github/workflows/samples-check.yml` runs it on every push. On `main` a failure is only noted on the run, which passes all the same, since Render waits for every check and a wrong page should not hold a deployment back.

Its tests write their own pages in a small invented repository, so no change to a real page can fail them. They run in the public check, which does hold a deployment back.
