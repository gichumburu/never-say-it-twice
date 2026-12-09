**Their words:**

> GH repo still private, run install now to test before repo is public

**What I did:**

- I installed the plugin from GitHub, using an empty Claude Code config each time, with both README routes:
  - the one-line `plugin install never-say-it-twice --marketplace gichumburu/never-say-it-twice`
  - `marketplace add gichumburu/never-say-it-twice`, then `plugin install never-say-it-twice@never-say-it-twice`
- Because the repo is still private, I gave git the gichumburu token over HTTPS and sent SSH URLs to HTTPS. Nothing else differed from a public install.
- Both routes cloned `main` at `e6b4c8a`, installed version 0.1.0 and enabled it. The installed copy holds only `bin`, `hooks` and `lib`, and `nsit` is executable.
- I ran live `claude -p` sessions in a new git project with the copy installed from GitHub.
  - Session 1: the pnpm/npm decision was saved as two rules.
  - Session 2: Claude answered "use pnpm" with the reason.
- I found a bug:
  - In session 1, Claude worried that the `npm` rule would also catch `pnpm`. It changed the rule's command pattern itself, to a pattern with `[[:space:]]`, which Python's `re` does not understand.
  - The rule then no longer caught `npm install` at all; I checked it directly against the hook. The hook only printed a Python warning, and nothing told Claude or the person that the rule had stopped working.
  - The pattern the plugin makes by itself was already whole-word, so it never catches `pnpm`. But the summary Claude sees shows only `npm`, so Claude couldn't tell.
- I changed no code. I proposed a fix to them:
  - say "whole word" in what the rule catches
  - check a new command pattern before saving it: turn `[:space:]`-style classes into Python ones, and refuse a pattern that breaks or no longer catches the rule's own target

**Files changed:**

- this log entry, on a new branch `chore/worklog-gh-install`

**Where it stands:**

The install from GitHub works. The fix for the command-pattern bug is waiting for their go-ahead. This entry is not on `main` yet.
