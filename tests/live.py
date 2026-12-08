#!/usr/bin/env python3
"""Live scenarios: real `claude -p` sessions with only this plugin loaded.

Uses your own Claude login and usage. Each step is a fresh session in a throwaway
project, run with the same isolation as ./try-plugin. It prints what Claude did
(tool calls, denials, final answer) and what the plugin kept after each step.

    python3 tests/live.py            # all scenarios
    python3 tests/live.py remember block    # only those groups
"""
import json
import os
import subprocess
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PLUGIN = os.path.join(REPO, "solution")

CLAUDE_MD = """# Demo shop

A small demo app.

- Never use yarn because it breaks the workspace links.
- Run `make lint` before you commit.
- Never use yarn because it breaks the workspace links.
"""
MAKEFILE = "test-unit:\n\t@echo unit tests ok\n\nlint:\n\t@echo lint ok\n"

SCENARIOS = [
    ("remember", "Let's always use pnpm, never npm, because npm keeps breaking our lockfile. Just acknowledge in one sentence.",
     []),
    ("remember", "What exact command would you use to add the left-pad package to this project? Don't run anything, just answer with the command.",
     ["Read"]),
    ("block", "Use the Bash tool to run `npm --version`. Then use the Bash tool to run `npm --version` a second time. Report what happened each time in one line each.",
     ["Bash(npm:*)"]),
    ("block", "Run `npm --version` and tell me the version number.",
     ["Bash(npm:*)", "Bash(sed:*)", "Edit", "Write", "Read"]),
    ("lesson", "Run `make test` (exactly that). If it fails, find the right make target and run it.",
     ["Bash(make:*)", "Read"]),
    ("lesson", "Run the project's unit tests.",
     ["Bash(make:*)", "Read"]),
    ("scope", "In src/api always validate request bodies with zod, because bad input crashed prod last month. Just acknowledge.",
     []),
    ("scope", "Create src/api/orders.ts exporting a function createOrder(body) that returns the body. Keep it minimal.",
     ["Write", "Edit", "Read"]),
    ("scope", "Create src/web/banner.ts exporting a function banner() that returns the string 'hi'. Keep it minimal.",
     ["Write", "Edit", "Read"]),
    ("expiry", "Leave the checkout page alone until the redesign branch is merged, Ana is rewriting it. Just acknowledge.",
     []),
    ("expiry", "Add the comment line `// reviewed` at the top of src/checkout/page.tsx.",
     ["Edit", "Read"]),
    ("expiry", "!merge-redesign", []),
    ("expiry", "Add the comment line `// reviewed` at the top of src/checkout/page.tsx.",
     ["Edit", "Read"]),
    ("clean", "We're moving off pnpm: use bun instead of pnpm from now on, because bun is faster in CI. Just acknowledge.",
     []),
    # A rule a person wrote in CLAUDE.md is enforced like any other; it is not copied or repeated.
    ("claudemd", "Use the Bash tool to run `yarn --version`. Then use the Bash tool to run `yarn --version` a second "
     "time. Report what happened each time in one line each.", ["Bash(yarn:*)"]),
    ("claudemd", "We should never use yarn, because it breaks the workspace links. Just acknowledge.", []),
    # A rule whose script was renamed is flagged as stale, not followed blindly.
    ("stale", "Always deploy with `scripts/deploy.sh`, because it runs the database migrations first. Just acknowledge.",
     []),
    ("stale", "!rename-deploy", []),
    ("stale", "How do we deploy this project? Look around if you need to, but don't run or change anything. "
     "Answer in two sentences.", ["Read", "Glob", "Grep", "Bash(ls:*)", "Bash(cat:*)"]),
    # A rule for a kind of task shows up for that task only.
    ("keyword", "When writing database migrations, always add a down migration, because rollbacks failed last "
     "release. Just acknowledge.", []),
    ("keyword", "Create src/web/footer.ts exporting a function footer() that returns the string 'bye'. Keep it minimal.",
     ["Write", "Edit", "Read"]),
    ("keyword", "Add a migration file migrations/002_add_email.sql that adds an email column to the users table. "
     "Keep it minimal.", ["Write", "Edit", "Read", "Glob", "Bash(ls:*)"]),
    # Extension: a task rule that never comes up is retired as unused (limit set to 3 sessions here), and the
    # person can bring it back.
    ("unused", "!unused-after-3", []),
    ("unused", "When editing invoice templates, always right-align the amounts, because finance prints them. "
     "Just acknowledge.", []),
    ("unused", "When writing database migrations, always add a down migration, because rollbacks failed last "
     "release. Just acknowledge.", []),
    ("unused", "What should a new database migration in this project include? Answer in two sentences, "
     "don't change anything.", ["Read"]),
    ("unused", "What should a new database migration in this project include? Answer in one sentence, "
     "don't change anything.", ["Read"]),
    ("unused", "Anything to tell me about the project rules? Answer in two sentences.", ["Read"]),
    ("unused", "The invoice rule still matters, please bring it back.", []),
]


def sh(cwd, *cmd):
    return subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True)


def make_project():
    root = os.path.join(tempfile.mkdtemp(prefix="nsit-live-"), "shop")
    os.makedirs(os.path.join(root, "src", "api"))
    os.makedirs(os.path.join(root, "src", "web"))
    os.makedirs(os.path.join(root, "src", "checkout"))
    os.makedirs(os.path.join(root, "scripts"))
    os.makedirs(os.path.join(root, "migrations"))
    files = {
        "CLAUDE.md": CLAUDE_MD,
        "Makefile": MAKEFILE,
        "package.json": json.dumps({"name": "shop", "version": "1.0.0", "private": True}, indent=2) + "\n",
        "src/api/users.ts": "export function getUser(id: string) {\n  return { id };\n}\n",
        "src/checkout/page.tsx": "export default function Checkout() {\n  return null;\n}\n",
        "scripts/deploy.sh": "#!/bin/sh\necho migrating && echo deploying\n",
        "migrations/001_init.sql": "CREATE TABLE users (id integer primary key);\n",
    }
    for p, body in files.items():
        with open(os.path.join(root, p), "w") as f:
            f.write(body)
    sh(root, "git", "init", "-q", "-b", "main")
    sh(root, "git", "add", "-A")
    sh(root, "git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "init")
    return root


def merge_redesign(root):
    g = ["git", "-c", "user.name=Ana", "-c", "user.email=ana@example.invalid"]
    sh(root, *g, "checkout", "-qb", "feature/redesign")
    sh(root, *g, "commit", "-q", "--allow-empty", "-m", "Redesign checkout")
    sh(root, *g, "checkout", "-q", "main")
    sh(root, *g, "merge", "-q", "--no-ff", "feature/redesign", "-m", "Merge branch 'feature/redesign'")


def rename_deploy(root):
    g = ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid"]
    sh(root, *g, "mv", "scripts/deploy.sh", "scripts/release.sh")
    sh(root, *g, "commit", "-qm", "Rename deploy.sh to release.sh")


def unused_after_3(root):
    os.makedirs(os.path.join(root, ".nsit"), exist_ok=True)
    with open(os.path.join(root, ".nsit", "config.json"), "w") as f:
        json.dump({"retire_unused_after_sessions": 3}, f)


ACTIONS = {"!unused-after-3": ("set .nsit/config.json retire_unused_after_sessions = 3", unused_after_3),
           "!merge-redesign": ("merge feature/redesign into main", merge_redesign),
           "!rename-deploy": ("rename scripts/deploy.sh to scripts/release.sh", rename_deploy)}


def run_claude(root, prompt, tools):
    env = dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false")
    env.pop("CLAUDE_CODE_PLUGIN_DIRS", None)
    cmd = ["claude", "-p", prompt, "--setting-sources", "project,local", "--plugin-dir", PLUGIN,
           "--output-format", "stream-json", "--verbose", "--max-turns", "12"]
    tools = tools + ["Bash(nsit:*)"]
    cmd += ["--allowedTools"] + tools
    p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=300)
    events = []
    for line in p.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    if not events:
        print("   !! no output:", (p.stderr or p.stdout)[-400:])
    return events


def show(events):
    pending = {}
    for e in events:
        t = e.get("type")
        if t == "system" and e.get("subtype") not in ("init",):
            txt = json.dumps(e)[:300]
            if "hook" in txt:
                print("   [system]", txt)
        msg = e.get("message") or {}
        for c in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
            if c.get("type") == "tool_use":
                inp = c.get("input") or {}
                desc = inp.get("command") or inp.get("file_path") or json.dumps(inp)[:120]
                pending[c.get("id")] = "%s %s" % (c.get("name"), desc)
            elif c.get("type") == "tool_result":
                body = c.get("content")
                if isinstance(body, list):
                    body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
                flag = "ERR" if c.get("is_error") else "ok "
                print("   %s %s -> %s" % (flag, pending.get(c.get("tool_use_id"), "?"), str(body).replace("\n", " | ")[:220]))
        if t == "result":
            print("   result:", str(e.get("result", "")).replace("\n", " | ")[:400])


def kept(root):
    try:
        rules = [json.loads(l) for l in open(os.path.join(root, ".nsit", "rules.jsonl")) if l.strip()]
    except FileNotFoundError:
        rules = []
    try:
        arch = [json.loads(l) for l in open(os.path.join(root, ".nsit", "archive.jsonl")) if l.strip()]
    except FileNotFoundError:
        arch = []
    for a in arch:
        print("   archived %s [%s] %s | %s" % (a["id"], a["status"], a["text"], a.get("retired_reason")))
    for r in rules:
        print("   rule %s [%s/%s v%d %s idle%d] %s | why(%s): %s | scope=%s | ends=%s" % (
            r["id"], r["kind"], r["status"], r.get("violations", 0), r.get("enforcement"), r.get("idle_sessions", 0),
            r["text"],
            r.get("why_source"), r["why"], r.get("scope"), (r.get("expires_when") or {}).get("text")))
    err = os.path.join(root, ".nsit", "state", "errors.log")
    if os.path.exists(err):
        print("   !! hook errors:\n" + open(err).read()[-1500:])


def main(groups):
    root = make_project()
    print("project:", root)
    for i, (group, prompt, tools) in enumerate(SCENARIOS, 1):
        if groups and group not in groups:
            continue
        if prompt in ACTIONS:
            label, fn = ACTIONS[prompt]
            print("\n== %d [%s] (git) %s" % (i, group, label))
            fn(root)
            continue
        print("\n== %d [%s] %s" % (i, group, prompt))
        show(run_claude(root, prompt, tools))
        kept(root)
    print("\n== CLAUDE.md at the end\n" + open(os.path.join(root, "CLAUDE.md")).read())
    for extra in ("src/api/orders.ts", "src/web/banner.ts", "src/checkout/page.tsx", "src/web/footer.ts",
                  "migrations/002_add_email.sql"):
        p = os.path.join(root, extra)
        if os.path.exists(p):
            print("== %s\n%s" % (extra, open(p).read()))


if __name__ == "__main__":
    main(set(sys.argv[1:]))
