# never-say-it-twice

A Claude Code plugin that gives Claude a project memory. It records what you agree as you work, along with who said it, when and why. It brings a rule back only in the files or tasks it belongs to, ends rules when their condition is met, learns from failed commands, and blocks a rule that keeps getting broken.

All of this runs in hooks, so it behaves the same way every time. The plugin makes **no model calls and no network calls**.

## Install

You need Claude Code and `python3` 3.9 or newer (the version macOS ships is enough). Only the standard library is used. `git` is optional, and makes expiry and authorship work better.

```
/plugin install never-say-it-twice --marketplace gichumburu/never-say-it-twice
```

Or add the marketplace first, then install from it:

```
/plugin marketplace add gichumburu/never-say-it-twice
/plugin install never-say-it-twice@never-say-it-twice
```

Or install from a clone, from a terminal:

```
git clone https://github.com/gichumburu/never-say-it-twice.git
claude plugin install never-say-it-twice --marketplace ./never-say-it-twice
```

Restart Claude Code after installing. There is nothing to configure. The plugin starts working in the next session of any project.

## What it does

| Job | What happens |
| --- | --- |
| **Remember what was agreed, and why** | When your message contains a decision ("let's always use pnpm, never npm, because it breaks the lockfile"), the plugin saves it straight away. It records the rule, the reason, who said it, when, and your exact words. Claude is told the rule's id and refines the scope or reason if needed. Next session, the rule is in `CLAUDE.md`, or it's shown when it applies. |
| **Know when a rule stops applying** | "Leave checkout alone **until the redesign branch is merged**" ends by itself: at the first session start after that branch is merged, the rule is retired, and Claude is told it no longer applies. Squash merges count as well, where the PR's commit lands on main and the branch is deleted. Dates, versions and deleted files work the same way. If a rule names a file or script that no longer exists, it's marked stale and Claude is asked to fix it, keeping the original reason. |
| **Apply a rule only where it belongs** | Rules about specific files are shown the first time Claude edits a matching file in a session, and nowhere else. Rules about a kind of task ("when writing database migrations, always add a down migration") are shown when your message is about that task. Only project-wide rules go in `CLAUDE.md`. |
| **Learn from what went wrong** | When a command fails and a related one then works (`make test` fails, `make test-unit` passes), the plugin saves a lesson. The next session uses the working command first. |
| **Keep the instructions clean** | A new rule that contradicts an old one replaces it instead of piling up. If the old rule is a line you wrote in `CLAUDE.md`, that line is rewritten in place. Saying the same thing again, in other words, doesn't create a duplicate or reset the rule, and duplicate lines in `CLAUDE.md` are removed. A temporary rule (one with an end) only sets the lasting one aside: when it ends, or you retire or drop it, the lasting rule applies again, in `CLAUDE.md` too. |
| **Stop a rule being broken again** | The first time Claude breaks a rule (runs `npm`, edits a frozen file, imports a banned library), it gets a warning that cites the rule. The second time, the action is blocked, and the block message gives the rule's reason. This covers rules you wrote in `CLAUDE.md` as well as captured ones. Only you can lift a blocking rule. `nsit retire` / `supersede` / `drop` refuse to touch one unless your latest message asks for it, and Claude can't edit `.nsit/` directly. A command rule catches the command as its own word (`npm`, never `pnpm`), and a new pattern that Python can't read, or that would no longer catch the rule's own command, is refused, so a rule can't be switched off by accident. |

### What counts as a decision

The plugin captures sentences such as:
- "always…", "never…", "from now on…", "we agreed…"
- "use X instead of Y", "prefer X over Y"
- "leave X alone until…", "in this repo we…"
- "don't…" when it comes with a reason or a lasting word, or names a specific thing ("don't use lodash", "stop adding console.log calls", "don't push to main")

It only reads what you wrote yourself. Command input and output (`!` commands), pasted blocks, fenced code, and templates the app adds are ignored, so they can't record a rule or lift one. Words inside links and names (`never-say-it-twice`) don't count.

It doesn't capture questions, or instructions that are only about the current reply ("just answer, don't run anything", "don't change the tests yet").

If a capture is wrong, Claude removes it with `nsit drop <id>`.

## Extension: retire rules that never matter

A rule for specific files or a kind of task that never comes up is noise, so the plugin retires it.
- **What counts as used:** each time a rule is shown because its files were touched or its task came up, it records `uses`, `last_used` and resets `idle_sessions`.
- **When it's retired:** at the start of each new session, file and task rules that didn't come up get one session older. After 15 sessions without coming up, the rule moves to the archive with status `unused` and a reason ("did not come up in 15 sessions (last used 2026-12-01)"). Claude is told, and tells you.
- **What is never retired this way:** project-wide rules, rules that catch or block something, rules with an end condition, rules that were broken, and lines you wrote in `CLAUDE.md`. These matter by being there.
- **Bringing one back:** `nsit restore <id>` puts it back as it was, with its reason and author.
- **Changing the limit:** set `{"retire_unused_after_sessions": 30}` in `.nsit/config.json`, or `0` to turn it off.

## What it writes, and where

Everything stays inside the project folder. Nothing is written to your home folder or sent anywhere.

| Path | What | Commit it? |
| --- | --- | --- |
| `.nsit/rules.jsonl` | Active rules and lessons, one JSON object per line. This is the source of truth. | Yes, to share the memory with your team. |
| `.nsit/archive.jsonl` | Rules that ended, were replaced, were retired or went unused, each with the reason and date. | Yes |
| `.nsit/config.json` | Optional settings you write yourself; today only `retire_unused_after_sessions`. | Yes |
| `.nsit/ignore.json` | `CLAUDE.md` lines you marked as not being rules (`nsit drop`). | Yes |
| `.nsit/.gitignore` | Keeps `state/` out of git. | Yes |
| `.nsit/state/` | Per-session scratch files: which rules were already shown, recent failed commands, a lock file, and `errors.log` if a hook fails. Safe to delete. | No (ignored) |
| `CLAUDE.md` | One managed block between `<!-- nsit:begin -->` and `<!-- nsit:end -->` lists the project-wide rules and lessons. Outside that block, the plugin only rewrites a line you wrote when a newer rule replaces it, removes a line when its rule ends, and removes exact duplicates. It creates `CLAUDE.md` if the project has none and there is something to write. | Yes |

### One record

```json
{"id": "r-0c537a3", "kind": "rule", "text": "Never use npm",
 "why": "npm keeps breaking our lockfile", "why_source": "stated",
 "who": "user (Ada)", "when": "2026-12-07T14:03:15Z",
 "source": {"origin": "prompt", "session": "a7908414-…", "quote": "Let's always use pnpm, never npm, because npm keeps breaking our lockfile."},
 "scope": {"paths": [], "keywords": [], "tools": []},
 "expires_when": null, "anchors": [], "supersedes": null,
 "violations": 0, "enforcement": "remind",
 "forbid": {"command": "(?:^|[\\s;&|(`])npm(?=\\s|$|;|&|\\|)", "target": "npm"},
 "status": "active"}
```

- **Required fields:** `id`, `text`, `why`, `who`, `when`, `source` and `scope`.
- **`why_source`:** says whether the reason was stated, inferred by Claude, or taken from `CLAUDE.md`.
- **`id`:** comes from the rule's text, so the same decision always gets the same id.
- **`source.origin`:** `prompt` (you said it), `cli` (Claude recorded it), `claude.md` (a line you wrote) or `failure` (a lesson).
- **`who`:** for rules you state, this is "user" plus your `git config user.name`. For lines in `CLAUDE.md`, it's the author from `git blame`.
- **`uses`, `last_used`, `idle_sessions`:** appear on file and task rules once they are shown or a session passes; see the extension above.

### Secrets

Every value passes through a redaction step before it is written, so `.nsit/` and `CLAUDE.md` are kept free of secrets. The redaction masks:
- API keys and tokens: Anthropic, GitHub, AWS, Slack, Stripe and npm keys, and JWTs
- private keys
- passwords inside URLs
- webhook links (Slack, Discord, Teams, Zapier and other `/hooks/` or `/webhook/` links) and `?key=` / `?sig=` values
- codes said in words ("the door code is …", "alarm code: …", "use … as the gate code")
- `Authorization` headers
- `PASSWORD=` / `--token` style values
- "the password is …" phrases
- any secret-looking value within a few words of a secret word ("the stripe key pk-…", "db pw is …", "token is: …")
- long random-looking strings

It works on patterns, so a secret said in other words can still get through.

The plugin never reads `.env` files. `tests/test_redact.py` and `tests/test_jobs.py` check that none of these reach the store.

## How it works

| Hook | Does |
| --- | --- |
| `SessionStart` | Reads the rule-like lines in `CLAUDE.md` into the store, ends expired rules, flags stale ones, retires unused ones, rewrites the managed block, and gives Claude a short summary. |
| `UserPromptSubmit` | Captures decisions in your message, replaces contradicted rules, counts a broken rule when you complain ("I told you not to…"), and shows rules for the task you describe. |
| `PreToolUse` (Edit, Write, MultiEdit, NotebookEdit, Bash) | Shows rules for the file being touched. Warns on the first break of a rule and denies the second. |
| `PostToolUseFailure` (Bash) | Remembers the failed command and its error for a short while. |
| `PostToolUse` (Bash) | If a related command now works, saves "X fails here, use Y" as a lesson. |

Hook commands run `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" <event>`. A hook that fails writes the redacted traceback to `.nsit/state/errors.log` and never interrupts your session.

The only other programs the plugin runs are local, read-only `git` commands:
- `rev-parse`, `config user.name` and `ls-files`
- `blame` on `CLAUDE.md`
- `branch --merged`, `log --merges`, `tag` and `symbolic-ref`

### The `nsit` command

The plugin's `bin/` folder is on Claude's PATH, so Claude, or you through Claude, can manage rules with `nsit`:

```
nsit add "<rule>" --why "<reason>" (--path GLOB | --keyword WORD | --global) [--until "<condition>"]
         [--forbid-command REGEX | --forbid-path GLOB | --forbid-content REGEX] [--block]
nsit amend <id> [--why ... --path ... --keyword ... --until ... --forbid-... ]
nsit supersede <id> "<new rule>" [--why "<reason>"] # replace a rule, keeping its reason unless a new one is given
nsit retire <id> --reason "<why it ended>"         # end a rule; it moves to the archive
nsit drop <id>                                      # remove a capture that was never a rule
nsit list [--archive] [--json] | nsit show <id> | nsit for path <file> | nsit for task "<text>"
nsit restore <id>                                   # bring a retired or unused rule back from the archive
nsit check                                          # list rules that have ended or gone stale
```

`nsit add` refuses a rule that has no `--why` or no scope.

## Limits

- Capture works by pattern matching, not a model. Unusual phrasing can be missed, and Claude can always record it with `nsit add`.
- A sentence that holds two decisions is split in two only for the "use X, never Y" shape ("Always use pnpm, never npm"). Other compound sentences stay one rule, and replacing it replaces both halves.
- Only the project's top-level `CLAUDE.md` is read and edited.

## Development

```bash
python3 -m unittest discover -s tests   # 74 tests: redaction and all six jobs, in a throwaway git repo
python3 tests/live.py                   # real `claude -p` sessions for all six jobs, with only this plugin (uses your Claude usage)
./try-plugin ~/some-project             # try it by hand, without your own setup
./check                                 # hand-in checks
```

The plugin is in `solution/`:
- `hooks/hooks.json` and `hooks/run.py` are the hook wiring.
- `bin/nsit` is the CLI.
- `lib/nsit/` holds the code: `redact`, `store`, `capture`, `scope`, `expiry`, `claudemd`, `render`, `hooks` and `cli`.

`.worklog/` is the build log kept during the hackathon.
