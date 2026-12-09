**Their words:**

> merged, do the fresh checkout install test

**What I did:**

- They said PR #8 is merged. I updated `main` and cloned a fresh copy of the repo into a scratch folder.
- I installed the plugin from it the way a new user would. I used an empty Claude Code config folder so my own setup wasn't involved.
  - The README command with the GitHub source failed, because the repo is still private. This has to be tried again once it is public.
  - The same command with the fresh clone as the source worked: the marketplace was added, the plugin installed and enabled, and `bin/nsit` stayed executable.
- I ran live `claude -p` sessions in a new, empty git project, using the installed copy:
  - Session 1: the pnpm/npm decision was saved as two rules, with who, when, the reason and the exact words, and went into CLAUDE.md.
  - Session 2: Claude read the rule and didn't run npm.
  - Session 3: asked again, Claude ran npm, and the plugin warned with the rule.
  - Session 4: Claude refused on its own.
  - I then sent `npm install` straight to the installed hook, and it was denied with the rule and its reason.
  - No hook errors.
- In the fresh clone, all tests pass on Python 3.9 and 3.13, and `./check` is all good.
- The README had no install route that works without the GitHub marketplace, so I added "install from a clone" on a new branch `docs/install-from-clone`.
- One more thing: `plugin.json` says the license is MIT, but the repo has no LICENSE file.

**Files changed:**

- `README.md`
- `.worklog/2026-12-08T163351Z-fresh-checkout-install-test.md`

**Where it stands:**

The install test passed from a local clone. The GitHub install has to be tried again once the repo is public. The README change is committed and pushed to `docs/install-from-clone`; there is no PR yet. Still open: whether to add a LICENSE file, the demo video, freezing `main`, making the repo public and submitting.
