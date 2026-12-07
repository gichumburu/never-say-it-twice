**Their words:**

> @"[removed]/Never Say It Twice — Hackathon Build Plan.md"
> https://github.com/proxify-hackathons/never-say-it-twice-starter

[pasted: their build plan for the hackathon, about 65 lines]

> Not yet

> this shouldnt go under mbarukinc, it should remain under my gichumburu gh personal account

> lets get started

Answers to my questions: local folder "[removed] (Recommended)"; repo "never-say-it-twice, private for now"; branch "feat/skeleton".

**What I did:**

- I read the starter kit (README spec, `check`, `try-plugin`, `CLAUDE.md`) and compared it with their plan. I wrote a revised plan outside this repo. Main gaps: a secret in kept files scores 0, no squash/rebase merges, plugin must also fix human-written CLAUDE.md lines, "until merged" expiry.
- I cloned the starter, created the private GitHub repo `gichumburu/never-say-it-twice`, pushed the starter's `main`, and allowed only merge commits (squash and rebase off).
- A helper agent read the Claude Code hooks and plugin docs for me. It reported that a failed Bash command fires `PostToolUseFailure` with `Exit code N` in `error`, and the output formats for context and denial.
- I built the plugin skeleton in `solution/`: hooks for SessionStart, UserPromptSubmit, PreToolUse, PostToolUse and PostToolUseFailure; a rule store in `.nsit/rules.jsonl` with an archive; secret redaction on every write; decision capture from prompts (who, when, why, quote, scope, end condition, what breaks it); expiry and staleness checks; a managed block in CLAUDE.md; failure-to-lesson pairing; reminder then block on the second break; and an `nsit` CLI.
- I wrote 25 tests (redaction plus all six jobs) and they pass on Python 3.9 and 3.13. `claude plugin validate` passes.
- A live `claude -p` run showed the hooks load and save a rule. The model part did not run because the Claude CLI login has expired. That run also exposed a bug ("never npm" with no verb was not blockable), which I fixed and tested.

**Files changed:**

- `.claude-plugin/marketplace.json`
- `solution/.claude-plugin/plugin.json`
- `solution/hooks/hooks.json`, `solution/hooks/run.py`
- `solution/bin/nsit`
- `solution/lib/nsit/__init__.py`, `redact.py`, `store.py`, `scope.py`, `capture.py`, `expiry.py`, `render.py`, `hooks.py`, `cli.py`
- `tests/test_redact.py`, `tests/test_jobs.py`
- `.worklog/2026-12-07T140338Z-plugin-skeleton.md`

**Where it stands:**

Not finished. The skeleton covers all six jobs and is committed on `feat/skeleton`, with no PR yet. Still to do: a full live test once they sign in again with `claude auth login`, importing existing CLAUDE.md lines into the store, and the README (`./check` still FAILs on it).
