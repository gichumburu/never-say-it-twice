**Their words:**

> import the existing CLAUDE.md lines next

**What I did:**

- I branched `feat/claude-md-import` off `main`.
- I added `solution/lib/nsit/claudemd.py`, which imports rule-like lines a person wrote in CLAUDE.md into the store as `origin: claude.md`. It takes bullets and imperative sentences, and skips code blocks, comments, our managed block and tagged blocks such as `<work-log>`. Who and when come from `git blame`, and each record keeps its line number.
- These lines stay the single copy: they are never repeated in the managed block. When a newer rule contradicts one, the line is rewritten in place. When one ends or is retired, its line is removed. Exact duplicate lines are removed. A line the person deletes retires its rule. `nsit drop` on a wrongly imported line keeps the line but stops treating it as a rule.
- I wired the sync into SessionStart (always), UserPromptSubmit and PreToolUse (only when CLAUDE.md changed), and into the CLI's add, supersede, retire and drop. `nsit amend --text` on a CLAUDE.md line now points to `nsit supersede`.
- "Never X" lines written in CLAUDE.md are now enforced: a reminder the first time, a block the second.
- I added 9 tests in `tests/test_claude_md.py`. All 34 tests pass on Python 3.9 and 3.13. `./check` is unchanged apart from the README FAIL.

**Files changed:**

- `solution/lib/nsit/claudemd.py` (new)
- `solution/lib/nsit/hooks.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/render.py`
- `solution/lib/nsit/store.py`
- `tests/test_claude_md.py` (new)
- `.worklog/2026-12-07T143055Z-import-claude-md-lines.md`

**Where it stands:**

Done on the branch and pushed, with no PR yet. A live test with Claude itself still needs them to run `claude auth login`. The README is still to write.
