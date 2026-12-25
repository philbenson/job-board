# Repository tools

This folder holds one tool, the check that keeps private details out of this public repository. Read this page before you commit: the check stops a commit or a push only once you have [turned its hooks on](#the-git-hooks).

## The public-content check

This repository is public. `public_check.py` keeps three things out of it:

- the name of the private repository that holds this project's planning notes, in any spelling within one line: any case, hyphens, underscores, dots, spaces, inside a path, or run together. The script holds only SHA-256 hashes of the name, never the name itself;
- email addresses, except documentation domains (`example.com`, `example.org`, `example.net` and their subdomains), GitHub's no-reply addresses (`…@users.noreply.github.com`), `noreply@github.com` and `git@github.com`. A URL with a user and password has the same shape as an address, so test and deployment URLs use `example.com` hosts. The name and the domain may have accented letters;
- phone numbers: North American numbers whose area code and exchange start with 2 to 9, and `+` followed by 10 to 15 digits. The parts of a North American number are separated by a dot, a slash, a space or a dash, the no-break ones of word processors and web pages included. Three limits or sizes of three, three and four digits, joined by slashes or dashes, look the same and are refused: put spaces around each one, as in `250 / 500 / 1000`. Numbers in the fictional range `555-0100` to `555-0199` are allowed, so test data uses those.

It looks at:

- the contents of every text file, and the path of every file;
- commit messages, comment lines included, since git keeps them for `git commit -m` and `-F`. In a message written in an editor, what stands below the line that `git commit --verbose` puts above its diff is left out;
- commit authors and committers;
- branch and tag names;
- what an annotated tag says: the name it was made under, its tagger and its message.

A file with a NUL byte in its first 8 KB, or that is not UTF-8, is skipped as binary; its path is still checked.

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

```sh
python3 -m unittest discover -s tools/tests
```

The tests build throwaway git repositories in a temporary folder, with git's user and system configuration ignored and `example.com` identities, and never run `git commit`. Every positive case is assembled from pieces at run time, so the test file passes the check itself.

### The git hooks

`.githooks/pre-commit` runs the check with `--staged`, `.githooks/commit-msg` with `--message-file`, and `.githooks/pre-push` with `--pushed`. The pre-push hook is what catches a commit identity, such as a personal `user.email` in a fresh clone, before it is published.

Git does not turn on a repository's hooks by itself, so a fresh clone checks nothing until you run this in it, once:

```sh
sh tools/install-hooks.sh
```
