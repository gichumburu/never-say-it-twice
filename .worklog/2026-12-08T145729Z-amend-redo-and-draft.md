**Their words:**

> merged, fix the amend redo and draft flag

**What I did:**

- They said PR #5 is merged. I updated `main` and made a branch `fix/amend-and-draft` off it.
- Amend redo:
  - Cause: when a rule was saved, Claude was told its scope but not its end condition or what it catches. So it set them again with `nsit amend`. All three earlier live runs did this for the checkout rule.
  - Each saved rule now also shows when it ends and what it catches, for example "ends when the redesign branch is merged (checked by itself at session start), catches edits to src/checkout/**".
  - The note after a capture now says these are already set and should not be set again. Claude should change only what is wrong or missing, and do nothing if nothing is.
  - `nsit amend` that changes nothing now says "nothing changed".
- Draft flag: nothing ever read it, so I removed it. Captured rules no longer carry `draft`.
- Tests: I added three, for the new context, a no-op amend and no `draft` field. All 50 pass on Python 3.9 and 3.13. `./check` is all good.
- Live run of the remember, block, expiry and clean scenarios with real `claude -p` sessions:
  - Claude made no `nsit amend` calls.
  - Recall, block, expiry and replace all behaved as before.
  - The store holds no `draft` fields, and there were no hook errors.

**Files changed:**

- `solution/lib/nsit/render.py`
- `solution/lib/nsit/hooks.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/capture.py`
- `tests/test_jobs.py`
- `.worklog/2026-12-08T145729Z-amend-redo-and-draft.md`

**Where it stands:**

Done, committed and pushed to `fix/amend-and-draft`. The PR is not opened yet; waiting for them to say so. Still open: more live scenarios (staleness, CLAUDE.md enforcement and duplicates, keyword scope), extensions, making the repo public, the demo video and submitting.
