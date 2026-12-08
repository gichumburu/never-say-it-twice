**Their words:**

> Add an extension

**What I did:**

- I read the extension ideas in the original challenge brief and built "retire instructions that never matter". It was the one already on our list.
- How it works:
  - A rule for specific files or a kind of task now records `uses`, `last_used` and `idle_sessions` each time it is shown.
  - At each new session start, such rules that didn't come up get one session older. Resumes and compactions don't count.
  - After 15 idle sessions the rule moves to the archive as `unused`, with a reason, and Claude is told to mention it.
  - The limit is set in `.nsit/config.json`, and `0` turns it off.
  - Never retired this way: project-wide rules, rules that catch or block something, rules with an end condition, rules that were broken, and CLAUDE.md lines.
  - New command `nsit restore <id>` brings a rule back from the archive. It refuses for a rule that was replaced.
- A live run of a new `unused` scenario (limit 3):
  - The invoice rule was retired after 3 sessions, and the migration rule, used every session, stayed.
  - Claude mentioned it, and on request ran `nsit restore`.
- That first run showed two small things, which I fixed:
  - The invoice rule's task word was "template", which is too broad, and Claude narrowed it itself. Capture now skips generic words like template/page/file.
  - The retire reason read awkwardly, so I reworded it.
- A second live run was clean: no amend, the restore worked, no hook errors.
- Tests: I added 5. All 60 pass on Python 3.9 and 3.13. `./check` reports no FAIL.
- I updated the README: a new Extension section, plus config.json, the new fields and `nsit restore`. The example record was also still the old combined pnpm/npm rule, so I updated it.
- I had started editing on `main` by mistake. I moved the work to a new branch `feat/retire-unused` before committing anything.

**Files changed:**

- `solution/lib/nsit/store.py`
- `solution/lib/nsit/hooks.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/capture.py`
- `tests/test_jobs.py`
- `tests/live.py`
- `README.md`
- `.worklog/2026-12-08T151552Z-extension-retire-unused.md`, plus the status entry from before

**Where it stands:**

Done, committed and pushed to `feat/retire-unused`. The PR is not opened yet; waiting for them to say so. Still open: a test install from a fresh checkout, the demo video, freezing `main`, making the repo public and submitting.
