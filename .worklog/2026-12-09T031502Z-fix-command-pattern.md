**Their words:**

> Yes, fix it

**What I did:**

- I made a branch `fix/command-pattern` off `chore/worklog-gh-install`, so the last log entry comes along with it.
- I fixed the bug where Claude could switch off a command rule without meaning to:
  - What Claude is told a rule catches now says it matches `npm` "as its own word (never inside a longer word)", so Claude knows `pnpm` is safe.
  - `nsit amend` / `add` / `supersede` now check a new `--forbid-command` or `--forbid-content` pattern before saving it:
    - shell-style bits (`[[:space:]]`, `\<`, `\>`) are turned into Python's own
    - a pattern that is invalid, or no longer catches the rule's own target, is refused with a message saying to leave it
  - The hook converts the same way when it matches, so a rule saved earlier with `[[:space:]]` still works, and Python's warnings are no longer printed.
- Tests: I added 2. All 62 pass on Python 3.9 and 3.13, with Python warnings treated as errors.
- A live re-run of the pnpm/npm capture, three times in fresh projects:
  - Claude didn't touch the pattern in any run.
  - The rule caught `npm install` and not `pnpm install`.
  - No hook errors.
  - In one run, Claude itself said the rule doesn't match `pnpm`.
- I checked the refusal message by hand. I updated the README's blocking row and the test count. `./check` is all good.

**Files changed:**

- `solution/lib/nsit/capture.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/hooks.py`
- `solution/lib/nsit/render.py`
- `tests/test_jobs.py`
- `README.md`
- this log entry

**Where it stands:**

Done, committed and pushed to `fix/command-pattern`. The PR is not opened yet; waiting for them to say so. It is about 03:30 UTC, and the deadline is 08:00 UTC.
