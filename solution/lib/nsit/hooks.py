"""Hook handlers. Each takes the hook's stdin JSON and returns the JSON to print (or None).

All the scored behaviour lives here, so it runs the same way every time
instead of depending on Claude remembering to do it.
"""
import datetime
import re
import time
import warnings

from . import capture, claudemd, expiry, render, scope, store
from .redact import redact

ESCALATE_AFTER = 1  # a rule broken this many times before gets blocked on the next try
UNUSED_AFTER = 15  # sessions a file or task rule may go without coming up before it is retired as unused
FAILURE_WINDOW_S = 30 * 60
DIAGNOSTIC = {"ls", "cat", "cd", "echo", "pwd", "which", "type", "grep", "rg", "find", "head", "tail", "less", "wc",
              "git", "env", "printenv", "true", "sleep", "date", "file", "stat", "tree", "command", "whoami", "jq"}
GOALS = {"test", "tests", "build", "lint", "start", "dev", "serve", "migrate", "install", "format", "fmt", "typecheck",
         "check", "deploy", "run", "compile", "bundle", "seed", "e2e", "unit"}
MANAGERS = {"npm", "pnpm", "yarn", "bun", "npx", "python", "python3", "uv", "poetry", "pipenv", "make", "go", "cargo",
            "run", "exec", "-m"}
COMPLAINT_RE = re.compile(
    r"\b(?:i told you|told you|i said|as i said|we agreed|again\b|you keep|stop doing|how many times|"
    r"i asked you not|didn'?t i say|remember,? we)\b", re.I)
USAGE = (
    "Record a decision: nsit add \"<rule>\" --why \"<reason>\" (--path GLOB | --keyword WORD | --global) "
    "[--until \"<condition>\"] [--forbid-command REGEX | --forbid-path GLOB | --forbid-content REGEX]. "
    "Fix one: nsit amend <id> ...; replace one: nsit supersede <id> \"<new rule>\" --why \"...\"; "
    "end one: nsit retire <id> --reason \"...\"; bring one back from the archive: nsit restore <id>; "
    "list: nsit list.")


def _out(event, context=None, **extra):
    hso = {"hookEventName": event}
    if context:
        hso["additionalContext"] = context[:9500]
    hso.update(extra)
    if len(hso) == 1:
        return None
    return {"hookSpecificOutput": hso}


def _shown(root, session):
    return set(store.read_state(root, "shown-%s.json" % (session or "x"), []) or [])


def _mark_shown(root, session, ids):
    if not ids:
        return
    before = _shown(root, session)
    store.write_state(root, "shown-%s.json" % (session or "x"), sorted(before | set(ids)))
    store.mark_used(root, set(ids) - before)


def _can_go_unused(r):
    """Only rules for specific files or tasks that guard nothing: the rest matter by being there."""
    return (r.get("status") == "active" and r.get("kind") == "rule" and not store.is_global(r)
            and not r.get("forbid") and not r.get("expires_when") and r.get("enforcement") != "block"
            and not int(r.get("violations") or 0) and (r.get("source") or {}).get("origin") != "claude.md"
            and r.get("placed") != "CLAUDE.md")


def _retire_unused(root, session, source):
    """Once per new session: age each file/task rule that did not come up, retire it after the limit."""
    if source not in ("startup", "clear", None):
        return []
    last = store.read_state(root, "idle_counted.json", {}) or {}
    if session and last.get("session") == session:
        return []
    store.write_state(root, "idle_counted.json", {"session": session})
    cfg = store.read_json(root, "config.json", {}) or {}
    try:
        limit = int(cfg.get("retire_unused_after_sessions", UNUSED_AFTER))
    except (TypeError, ValueError):
        limit = UNUSED_AFTER
    if limit <= 0:
        return []
    out = []
    for r in store.load(root):
        if not _can_go_unused(r):
            continue
        r = store.update(root, r["id"], lambda x: x.update(idle_sessions=int(x.get("idle_sessions") or 0) + 1))
        if r["idle_sessions"] >= limit:
            last = ("last used %s" % render.short_date(r["last_used"]) if r.get("last_used")
                    else "never used since it was agreed on %s" % render.short_date(r.get("when")))
            old = store.retire(root, r["id"], "unused: did not come up in %d sessions (%s)"
                               % (r["idle_sessions"], last), status="unused")
            claudemd.after_retire(root, [old])
            out.append(old)
    return out


def _tokens(text):
    return {w for w in re.findall(r"[a-z0-9][a-z0-9_.:-]+", (text or "").lower())
            if len(w) > 2 and w not in {"the", "and", "for", "you", "not", "use", "with", "this", "that", "don't",
                                         "dont", "never", "always", "should", "from", "now", "on", "instead"}}


def _similar(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


# ---------------------------------------------------------------- SessionStart

def session_start(inp):
    root = store.project_root(inp.get("cwd"))
    session = inp.get("session_id")
    store.ensure_store(root)
    store.write_state(root, "session.json", {"session_id": session, "started": store.now_iso()})
    if inp.get("source") in ("startup", "clear", "compact", None):
        store.write_state(root, "shown-%s.json" % (session or "x"), [])
    store.write_state(root, "claudemd.json", {})  # force a full CLAUDE.md sync
    synced = claudemd.sync_if_changed(root) or {}

    rules = store.load(root)
    ended, stale, back = [], [], []
    pending = list(rules)
    while pending:
        r = pending.pop(0)
        reason = expiry.check_expiry(root, r)
        if reason:
            old = store.retire(root, r["id"], "ended: " + reason, status="expired")
            returned, changes = claudemd.after_end(root, old)
            if changes:
                reason += "; its CLAUDE.md line was removed"
            ended.append((r, reason))
            back += returned
            pending += returned  # it may have ended too
            continue
        why_stale = expiry.check_stale(root, r)
        if why_stale and r.get("status") != "stale":
            store.update(root, r["id"], lambda x, w=why_stale: x.update(status="stale", stale_reason=w))
            stale.append((r, why_stale))
        elif why_stale:
            stale.append((r, why_stale))
        elif r.get("status") == "stale":
            store.update(root, r["id"], lambda x: (x.update(status="active"), x.pop("stale_reason", None)))
    unused = _retire_unused(root, session, inp.get("source"))
    rules = store.load(root)
    render.write_claude_md(root, rules)

    active = [r for r in rules if r.get("status") == "active"]
    scoped = [r for r in active if not store.is_global(r)]
    lines = ["[never-say-it-twice] Project memory is on: %d active rule(s) in .nsit/rules.jsonl. "
             "Project-wide rules are in CLAUDE.md; %d rule(s) for specific files or tasks will be shown when they apply."
             % (len(active), len(scoped))]
    if synced.get("imported"):
        lines.append("Imported %d rule(s) written in CLAUDE.md, so they are checked and enforced like the rest."
                     % len(synced["imported"]))
    if synced.get("removed_duplicates"):
        lines.append("Removed duplicate CLAUDE.md line(s): " + "; ".join(synced["removed_duplicates"]))
    if ended:
        lines.append("These rules have ended and were retired, so they no longer apply:")
        lines += ["- %s: %s (%s)" % (r["id"], r["text"], why) for r, why in ended]
    back = [r for r in back if r["id"] in {x["id"] for x in active}]
    if back:
        lines.append("A temporary rule ended, so what it had replaced applies again:")
        lines += ["- %s: %s" % (r["id"], r["text"]) for r in back]
    if stale:
        lines.append("These rules have gone stale because the code moved. Check the code and fix each one now "
                     "(nsit supersede <id> \"<corrected rule>\", which keeps the original reason, or "
                     "nsit retire <id> --reason \"...\" if it no longer applies):")
        lines += ["- %s: %s (%s)" % (r["id"], r["text"], why) for r, why in stale]
    if unused:
        lines.append("These rules never came up for a long time, so they were retired as unused and moved to the "
                     "archive. Tell the person in one line; if they say one still matters, run `nsit restore <id>`:")
        lines += ["- %s: %s (%s)" % (r["id"], r["text"], r["retired_reason"]) for r in unused]
    lines.append("When the person makes a decision, states a convention or corrects you, it is recorded "
                 "automatically; you will be told the id and can refine it. " + USAGE)
    return _out("SessionStart", "\n".join(lines))


# ---------------------------------------------------------------- UserPromptSubmit

def _bare(text):
    return re.sub(r"\W+", " ", text.lower()).strip()


def _find_same(rules, draft):
    """An active rule the draft only restates: it forbids the same thing, or says the same words."""
    target = ((draft.get("forbid") or {}).get("target") or "").lower()
    bare = _bare(draft["text"])
    for r in rules:
        if r.get("status") not in ("active", "stale") or r["id"] == draft["id"] or r.get("kind") != "rule":
            continue
        rf = r.get("forbid") or {}
        if target and (rf.get("target") or "").lower() == target \
                and bool(rf.get("command")) == bool((draft.get("forbid") or {}).get("command")):
            return r
        old = _bare(r["text"])
        if len(old.split()) >= 3 and len(bare.split()) >= 3 and (old in bare or bare in old) \
                and (r.get("scope") or {}).get("paths") == (draft.get("scope") or {}).get("paths"):
            return r
    return None


def _find_superseded(rules, draft):
    """An active rule the new draft contradicts or restates differently. Newest wins."""
    forbid = draft.get("forbid") or {}
    target = (forbid.get("target") or "").split()[0] if forbid.get("target") else None
    best, best_score = None, 0.0
    for r in rules:
        if r.get("status") not in ("active", "stale") or r["id"] == draft["id"] or r.get("kind") != "rule":
            continue
        text = r["text"].lower()
        # "use npm" is contradicted by "never use npm" / "use pnpm instead of npm"
        if target and re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(target.lower()), text) \
                and not re.search(r"\b(?:never|don'?t|do not|avoid|instead of)\b[^.]*%s" % re.escape(target.lower()), text):
            return r
        score = _similar(r["text"], draft["text"])
        same_scope = (r.get("scope") or {}).get("paths") == (draft.get("scope") or {}).get("paths")
        if score >= 0.5 and same_scope and score > best_score:
            best, best_score = r, score
    return best


def user_prompt_submit(inp):
    root = store.project_root(inp.get("cwd"))
    session = inp.get("session_id")
    full_prompt = inp.get("prompt") or ""
    # Command output and pasted text are not the person speaking: they record and lift nothing.
    prompt = capture.own_words(full_prompt)
    store.ensure_store(root)
    store.write_state(root, "session.json", {"session_id": session})
    # The person's latest words: only they can lift a blocking rule (see cli._person_allows).
    store.write_state(root, "last_prompt.json", {"session": session, "prompt": prompt[:4000]})
    claudemd.sync_if_changed(root)
    lines = []

    rules = store.load(root)
    # The person says a rule was broken: count it.
    if COMPLAINT_RE.search(prompt):
        best, score = None, 0.0
        for r in rules:
            if r.get("status") != "active":
                continue
            s = len(_tokens(r["text"]) & _tokens(prompt))
            if s >= 2 and s > score:
                best, score = r, s
        if best:
            def bump(x):
                x["violations"] = int(x.get("violations") or 0) + 1
                if x["violations"] > ESCALATE_AFTER and x.get("forbid"):
                    x["enforcement"] = "block"
            r = store.update(root, best["id"], bump)
            lines.append("The person says rule %s was broken (%d time(s) so far%s): %s Why: %s"
                         % (r["id"], r["violations"], ", it now blocks" if r["enforcement"] == "block" else "",
                            r["text"], r["why"]))

    recorded = []
    for d in capture.drafts_from_prompt(prompt, root, session):
        same = _find_same(rules, d)
        if same:
            if same.get("why_source") == "not_stated" and d.get("why_source") == "stated":
                same = store.update(root, same["id"], lambda x, w=d["why"]: x.update(why=w, why_source="stated"))
            recorded.append((same, False, []))
            continue
        old = _find_superseded(rules, d)
        if old:
            d["supersedes"] = old["id"]
        rule, created, retired = store.upsert(root, d)
        claudemd.after_retire(root, retired, rule)
        rule = store.find(store.load(root), rule["id"]) or rule
        recorded.append((rule, created, retired))
        rules = store.load(root)
    if recorded:
        render.write_claude_md(root, store.load(root))
        lines.append("Recorded from this message (already saved; do not ask the person to confirm):")
        for rule, created, retired in recorded:
            line = "- " + render.context_line(rule)
            if not created:
                line += " [already known; not duplicated]"
            for old in retired:
                verb = "sets aside, until this rule ends," if rule.get("expires_when") else "replaces"
                line += " [%s %s: %s%s]" % (verb, old["id"], old["text"],
                                                 "; the CLAUDE.md line was rewritten in place"
                                                 if claudemd.lives_in_claude_md(old) else "")
            lines.append(line)
        needs = [r for r, c, _ in recorded if r.get("why_source") == "not_stated"]
        lines.append(
            "The scope, end condition and what each rule catches are shown above and already set: do not set them "
            "again. Change only what is wrong or missing, without asking the person: if one is not a lasting rule "
            "run `nsit drop <id>`; if its scope is wrong run `nsit amend <id> --path GLOB` (files it applies to) or "
            "`--keyword WORD` or `--global`; if it says when it ends but shows no end condition, add `--until`; "
            "if it forbids something but shows nothing it catches, add `--forbid-command`/`--forbid-path`. "
            "If nothing is wrong, do nothing." +
            (" No reason was given for %s: infer the most likely reason from the conversation and run "
             "`nsit amend <id> --why \"...\" --why-inferred`." % ", ".join(r["id"] for r in needs) if needs else ""))

    # Rules for the task this prompt is about.
    shown = _shown(root, session)
    relevant = [r for r in store.load(root)
                if r.get("status") == "active" and not store.is_global(r) and r["id"] not in shown
                and r["id"] not in {x[0]["id"] for x in recorded} and scope.applies_to_prompt(r, full_prompt)]
    if relevant:
        lines.append("Project rules that apply to this task:")
        lines += ["- " + render.context_line(r) for r in relevant]
        _mark_shown(root, session, [r["id"] for r in relevant])
    return _out("UserPromptSubmit", "\n".join(lines) if lines else None)


# ---------------------------------------------------------------- PreToolUse

def _targets(tool, ti):
    paths = [ti.get(k) for k in ("file_path", "notebook_path", "path") if isinstance(ti.get(k), str)]
    content = ""
    if tool == "Write":
        content = ti.get("content") or ""
    elif tool == "Edit":
        content = ti.get("new_string") or ""
    elif tool == "MultiEdit":
        content = "\n".join(e.get("new_string") or "" for e in ti.get("edits") or [])
    elif tool == "NotebookEdit":
        content = ti.get("new_source") or ""
    command = ti.get("command") if tool == "Bash" else ""
    if command:
        paths += [p for p in capture.extract_paths(command)]
    return paths, content, command or ""


def _breaks(rule, rels, content, command, tool):
    f = rule.get("forbid") or {}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if command and f.get("command") and re.search(capture.python_regex(f["command"]), command):
                return "command matches"
            if content and f.get("content") and re.search(capture.python_regex(f["content"]), content):
                return "new code matches"
    except re.error:
        return None
    if f.get("paths") and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"):
        for rel in rels:
            if any(scope.path_matches(p, rel) for p in f["paths"]):
                if tool == "Bash" and not re.search(r"\b(?:rm|mv|sed\s+-i|cp|>|tee|truncate|git\s+(?:rm|mv|checkout))\b|>",
                                                     command):
                    return None  # reading a protected file is fine
                return "touches " + rel
    return None


def pre_tool_use(inp):
    root = store.project_root(inp.get("cwd"))
    session = inp.get("session_id")
    tool = inp.get("tool_name") or ""
    ti = inp.get("tool_input") or {}
    claudemd.sync_if_changed(root)
    paths, content, command = _targets(tool, ti)
    rels = [scope.relpath(p, root) for p in paths if p]
    rules = [r for r in store.load(root) if r.get("status") == "active"]

    # The store is changed only through nsit, which checks who asked; never by editing its files.
    touches_store = (tool != "Bash" and any(rel == ".nsit" or rel.startswith(".nsit/") for rel in rels)) or \
        (tool == "Bash" and re.search(r"(?:^|[\s'\"=/])\.nsit/", command or "")
         and re.search(r"\b(?:rm|mv|cp|sed\s+-i|tee|truncate|python3?|perl|echo|printf|cat\s*>)\b|>", command or ""))
    if touches_store and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"):
        return _out("PreToolUse", permissionDecision="deny", permissionDecisionReason=(
            "The project's rule store in .nsit/ is changed only with the nsit command (nsit add, amend, supersede, "
            "retire, drop), so every change keeps its who, when and why. Use nsit instead of editing these files."))

    reminders, notes = [], []
    for r in rules:
        hit = _breaks(r, rels, content, command, tool)
        if not hit:
            continue
        if r.get("enforcement") == "block" or int(r.get("violations") or 0) >= ESCALATE_AFTER:
            def esc(x):
                x["violations"] = int(x.get("violations") or 0) + 1
                x["enforcement"] = "block"
            r = store.update(root, r["id"], esc)
            render.write_claude_md(root, store.load(root))
            reason = ("Blocked by project rule %s: %s. Why: %s. It was agreed by %s on %s and has been broken %d "
                      "time(s), so it now blocks instead of reminding. Do it the way the rule says. Do not try to "
                      "remove or work around the rule yourself: only the person can lift it. If they want it changed, "
                      "ask them to say so; after their message you can run `nsit retire %s` or `nsit supersede %s`."
                      % (r["id"], r["text"], r["why"], r.get("who"), render.short_date(r.get("when")),
                         r["violations"], r["id"], r["id"]))
            return _out("PreToolUse", permissionDecision="deny", permissionDecisionReason=reason)

        def bump(x):
            x["violations"] = int(x.get("violations") or 0) + 1
        r = store.update(root, r["id"], bump)
        reminders.append("STOP: this %s breaks project rule %s (%s): %s Why: %s. Undo or redo it the way the rule "
                         "says unless the person explicitly asked for this. Breaking it again will be blocked."
                         % (tool, r["id"], hit, r["text"], r["why"]))

    shown = _shown(root, session)
    newly = []
    for r in rules:
        if r["id"] in shown or store.is_global(r):
            continue
        if any(scope.applies_to_path(r, rel) for rel in rels) or scope.applies_to_tool(r, tool):
            notes.append("- " + render.context_line(r))
            newly.append(r["id"])
    _mark_shown(root, session, newly)
    ctx = []
    if reminders:
        ctx += reminders
    if notes:
        ctx.append("Project rules for %s:" % (", ".join(rels) or tool))
        ctx += notes
    return _out("PreToolUse", "\n".join(ctx) if ctx else None)


# ---------------------------------------------------------------- failures -> lessons

def _clean_command(cmd):
    c = (cmd or "").strip()
    c = re.sub(r"^(?:cd\s+\S+\s*&&\s*)+", "", c)
    c = re.sub(r"^(?:[A-Z_][A-Z0-9_]*=\S*\s+)+", "", c)
    c = re.sub(r"\s*(?:2>&1|\|\s*(?:tail|head|grep|tee|less|cat)\b.*)$", "", c)
    c = re.sub(r"\s+2>&1\s*$", "", c)
    return redact(c.strip())


def _cmd_tokens(cmd):
    return [t for t in re.split(r"[\s;&|]+", cmd.lower()) if t and not t.startswith("-")]


def _related(failed, ok):
    tf, to = set(_cmd_tokens(failed)), set(_cmd_tokens(ok))
    if not tf or not to:
        return False
    head_ok = _cmd_tokens(ok)[0]
    if head_ok in DIAGNOSTIC:
        return False
    goals_f = {g for t in tf for g in GOALS if g in re.split(r"[:._/-]", t)}
    goals_o = {g for t in to for g in GOALS if g in re.split(r"[:._/-]", t)}
    if goals_f & goals_o:
        return True
    core_f, core_o = tf - MANAGERS, to - MANAGERS
    return bool(core_f and core_o and len(core_f & core_o) / float(len(core_f | core_o)) >= 0.34)


def _error_head(error):
    lines = [l.strip() for l in (error or "").splitlines() if l.strip()]
    if lines and lines[0].lower().startswith("exit code"):
        lines = lines[1:]
    # prefer the line that says what went wrong
    for l in lines:
        if re.search(r"not found|no such|missing script|unknown|cannot find|not recognized|enoent|error", l, re.I):
            return redact(l[:200])
    return redact((lines[0] if lines else "it exited non-zero")[:200])


def post_tool_use_failure(inp):
    if inp.get("tool_name") != "Bash" or inp.get("is_interrupt"):
        return None
    root = store.project_root(inp.get("cwd"))
    cmd = _clean_command((inp.get("tool_input") or {}).get("command"))
    if not cmd:
        return None
    failures = store.read_state(root, "failures.json", []) or []
    failures = [f for f in failures if time.time() - f.get("t", 0) < FAILURE_WINDOW_S][-19:]
    failures.append({"session": inp.get("session_id"), "command": cmd, "error": _error_head(inp.get("error")),
                     "t": time.time()})
    store.write_state(root, "failures.json", failures)
    # A lesson already covers this command: point at it.
    for r in store.load(root):
        if r.get("kind") == "lesson" and r.get("status") == "active" and (r.get("forbid") or {}).get("command"):
            try:
                if re.search(r["forbid"]["command"], cmd):
                    return _out("PostToolUseFailure", "Known problem (lesson %s): %s" % (r["id"], r["text"]))
            except re.error:
                continue
    return None


def post_tool_use(inp):
    if inp.get("tool_name") != "Bash":
        return None
    root = store.project_root(inp.get("cwd"))
    ok = _clean_command((inp.get("tool_input") or {}).get("command"))
    failures = store.read_state(root, "failures.json", []) or []
    if not ok or not failures:
        return None
    now = time.time()
    match = None
    for f in reversed(failures):
        if now - f.get("t", 0) > FAILURE_WINDOW_S or f.get("session") != inp.get("session_id"):
            continue
        if f["command"] != ok and _related(f["command"], ok):
            match = f
            break
    if not match:
        return None
    failures = [f for f in failures if f is not match and f.get("command") != match["command"]]
    store.write_state(root, "failures.json", failures)
    # Never learn "use X instead" when X breaks a rule the person set (e.g. pnpm is missing,
    # so Claude fell back to npm, which they banned): that would contradict them.
    active = [r for r in store.load(root) if r.get("status") == "active" and r.get("kind") == "rule"]
    if any(_breaks(r, [], "", ok, "Bash") for r in active):
        return None

    failed_words = match["command"].split()
    prefix = " ".join(failed_words[:2]) if len(failed_words) > 1 else failed_words[0]
    text = "`%s` fails in this project; use `%s` instead" % (match["command"], ok)
    rule = store.make_rule(
        text=text,
        why="`%s` failed with: %s" % (match["command"], match["error"]),
        who="observed by never-say-it-twice",
        source={"origin": "failure", "session": inp.get("session_id"), "quote": match["error"],
                "failed": match["command"], "worked": ok},
        scope=store.empty_scope(),
        kind="lesson",
        forbid={"command": capture._command_rx(prefix) if len(failed_words) > 1 else capture._command_rx(failed_words[0])},
    )
    # A newer lesson for the same failing command replaces the old one.
    for r in store.load(root):
        if r.get("kind") == "lesson" and (r.get("source") or {}).get("failed") == match["command"] and r["id"] != rule["id"]:
            rule["supersedes"] = r["id"]
    rule, created, _ = store.upsert(root, rule)
    render.write_claude_md(root, store.load(root))
    if not created:
        return None
    return _out("PostToolUse", "Learned (lesson %s): %s. It is saved for later sessions. If this is wrong (for "
                               "example the first command failed because of a bug, not because it is the wrong "
                               "command), run `nsit drop %s`." % (rule["id"], text, rule["id"]))


HANDLERS = {
    "SessionStart": session_start,
    "UserPromptSubmit": user_prompt_submit,
    "PreToolUse": pre_tool_use,
    "PostToolUse": post_tool_use,
    "PostToolUseFailure": post_tool_use_failure,
}
