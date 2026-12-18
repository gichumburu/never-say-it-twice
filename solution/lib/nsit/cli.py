"""nsit: the command Claude (or a person) uses to read and change the rule store."""
import argparse
import json
import re
import sys

from . import capture, claudemd, expiry, render, scope, store


def _scope_from(args, base=None):
    s = dict(base or store.empty_scope())
    if getattr(args, "global_", False):
        return store.empty_scope()
    if args.path:
        s["paths"] = args.path
    if args.keyword:
        s["keywords"] = [k.lower() for k in args.keyword]
    if args.tool:
        s["tools"] = args.tool
    return s


def _forbid_from(args, base=None):
    f = dict(base or {})
    target = f.get("target")
    for key, value in (("command", args.forbid_command), ("content", args.forbid_content)):
        if not value:
            continue
        pat, problem = capture.check_regex(value, target)
        if problem:
            old = (" It already catches `%s` as its own word only (never inside a longer word), so leave it."
                   % target) if f.get(key) and target else ""
            sys.exit("nsit: not saved: --forbid-%s %s: %s.%s" % (key, json.dumps(value), problem, old))
        f[key] = pat
    if args.forbid_path:
        f["paths"] = args.forbid_path
    return f or None


def _until(args):
    if not args.until:
        return None
    return capture.parse_until("until " + args.until) or {"type": "condition", "value": args.until,
                                                         "text": "until " + args.until}


def _who(args, root):
    if args.who:
        return args.who
    name = store.git_user(root)
    return "user" + (" (%s)" % name if name else "")


def _finish(root, rule, msg):
    render.write_claude_md(root, store.load(root))
    print(msg)
    print(render.context_line(rule))


_LIFT_RE = re.compile(
    r"\b(?:retire|remove|drop|delete|forget|lift|unblock|allow|override|cancel|scrap|undo|disable|ignore|"
    r"no longer|not anymore|anymore|any more|switch|switching|change|replace|update|instead|okay to|ok to|fine to|"
    r"go ahead|you can|you may)\b", re.I)


def _person_allows(root, rule):
    """A blocking rule can be lifted only when the person's latest message asks for it."""
    last = store.read_state(root, "last_prompt.json", {}) or {}
    prompt = last.get("prompt") or ""
    if not prompt:
        return False
    if rule["id"] in prompt:
        return True
    words = {w for w in re.findall(r"[a-z0-9][a-z0-9_.@-]{2,}", rule["text"].lower())
             if w not in {"always", "never", "use", "the", "and", "don't", "dont", "with", "from", "this", "that"}}
    said = set(re.findall(r"[a-z0-9][a-z0-9_.@-]{2,}", prompt.lower()))
    return bool(_LIFT_RE.search(prompt)) and bool(words & said)


def _guard_block(root, rid, action):
    r = store.find(store.load(root), rid)
    if r and r.get("enforcement") == "block" and not _person_allows(root, r):
        sys.exit("nsit: %s is a blocking rule (%s). Only the person can lift it: ask them, and run `nsit %s %s` "
                 "after their message says so." % (r["id"], r["text"], action, r["id"]))


def cmd_add(args, root, supersede=None):
    has_scope = args.path or args.keyword or args.tool or args.global_
    if not has_scope:
        sys.exit("nsit: say where the rule applies: --path GLOB, --keyword WORD, --tool NAME, or --global")
    if not args.why:
        sys.exit("nsit: a rule needs --why: the reason behind it")
    text = args.text
    rule = store.make_rule(
        text=text,
        why=args.why,
        why_source="inferred" if args.why_inferred else "stated",
        who=_who(args, root),
        source={"origin": "cli", "session": store.current_session(root), "quote": args.quote or text},
        scope=_scope_from(args),
        kind="lesson" if args.lesson else "rule",
        expires_when=_until(args),
        anchors=capture.existing_anchors(root, (args.anchor or []) + capture.extract_anchors(text)),
        forbid=_forbid_from(args),
        enforcement="block" if args.block else "remind",
        supersedes=supersede or args.supersedes,
    )
    if args.supersedes and not supersede:
        _guard_block(root, args.supersedes, "add --supersedes")
    rule, created, retired = store.upsert(root, rule)
    changes = claudemd.after_retire(root, retired, rule)
    rule = store.find(store.load(root), rule["id"]) or rule
    msg = ("added " if created else "already known, merged into ") + rule["id"]
    for old in retired:
        msg += "; replaced %s (%s), moved to the archive" % (old["id"], old["text"])
    for kind, _, _ in changes:
        msg += "; CLAUDE.md line %s" % ("rewritten in place" if kind == "replaced" else "removed")
    _finish(root, rule, msg)


def cmd_amend(args, root):
    if args.no_forbid or args.text:
        _guard_block(root, args.id, "amend")
    current = store.find(store.load(root), args.id)
    if current and args.text and claudemd.lives_in_claude_md(current):
        sys.exit("nsit: %s is a line in CLAUDE.md; change its wording with: nsit supersede %s \"<new rule>\" --why \"...\""
                 % (current["id"], current["id"]))

    def fn(r):
        if args.text:
            r["text"] = store.normalize_text(args.text)
        if args.why:
            r["why"] = store.normalize_text(args.why)
            r["why_source"] = "inferred" if args.why_inferred else "stated"
        if args.who:
            r["who"] = args.who
        if args.global_ or args.path or args.keyword or args.tool:
            r["scope"] = _scope_from(args, r.get("scope"))
        if args.until:
            r["expires_when"] = _until(args)
        if args.no_until:
            r["expires_when"] = None
        if args.anchor:
            r["anchors"] = capture.existing_anchors(root, args.anchor)
        if args.forbid_command or args.forbid_path or args.forbid_content:
            r["forbid"] = _forbid_from(args, r.get("forbid"))
        if args.no_forbid:
            r["forbid"] = None
        if args.block:
            r["enforcement"] = "block"
        if args.lesson:
            r["kind"] = "lesson"
        if r.get("status") == "stale":
            r["status"] = "active"
            r.pop("stale_reason", None)
    before = store.find(store.load(root), args.id)
    rule = store.update(root, args.id, fn)
    if before is not None and _same(before, rule):
        _finish(root, rule, "nothing changed: %s already has that" % rule["id"])
    else:
        _finish(root, rule, "amended " + rule["id"])


def _same(a, b):
    skip = ("updated",)
    return {k: v for k, v in a.items() if k not in skip} == {k: v for k, v in b.items() if k not in skip}


def cmd_supersede(args, root):
    _guard_block(root, args.id, "supersede")
    old = store.find(store.load(root), args.id)
    if not old:
        sys.exit("nsit: no active rule " + args.id)
    if not args.why:
        args.why = old["why"]
        args.why_inferred = old.get("why_source") == "inferred"
    if not (args.path or args.keyword or args.tool or args.global_):
        # keep the old rule's scope unless a new one is given
        args.path = old["scope"].get("paths") or None
        args.keyword = old["scope"].get("keywords") or None
        args.tool = old["scope"].get("tools") or None
        args.global_ = store.is_global(old)
    cmd_add(args, root, supersede=old["id"])


def _say_back(rules):
    for r in rules:
        print("%s applies again (%s); retire it too if it should not" % (r["id"], r["text"]))


def cmd_retire(args, root):
    _guard_block(root, args.id, "retire")
    r = store.retire(root, args.id, args.reason or "retired by request")
    # Only a temporary rule gives way again: retiring a lasting replacement does not revive what it replaced.
    back, removed = claudemd.after_end(root, r) if r.get("expires_when") else ([], claudemd.after_retire(root, [r]))
    render.write_claude_md(root, store.load(root))
    print("retired %s (%s), moved to .nsit/archive.jsonl%s"
          % (r["id"], r["text"], "; its CLAUDE.md line was removed" if removed else ""))
    _say_back(back)


def cmd_drop(args, root):
    _guard_block(root, args.id, "drop")
    r = store.drop(root, args.id)
    # It was never a rule, so it never replaced anything either.
    back = store.reinstate(root, r)
    if claudemd.lives_in_claude_md(r):
        if not any(claudemd.lives_in_claude_md(old) and claudemd.replace(root, r, old) for old in back):
            claudemd.ignore(root, r["id"])  # the line stays; it just isn't treated as a rule
    render.write_claude_md(root, store.load(root))
    print("dropped %s (%s): not kept" % (r["id"], r["text"]))
    _say_back(back)


def cmd_restore(args, root):
    try:
        r = store.restore(root, args.id)
    except store.StoreError as e:
        sys.exit("nsit: %s" % e)
    _finish(root, r, "restored %s from the archive" % r["id"])


def cmd_list(args, root):
    rules = store.load(root)
    if args.archive:
        rules = store.load_archive(root)
    if args.json:
        print(json.dumps(rules, indent=2, ensure_ascii=False))
        return
    if not rules:
        print("no rules yet")
        return
    for r in rules:
        print("%s [%s%s] %s" % (r["id"], r.get("kind"), "" if r.get("status") == "active" else ", " + r.get("status", ""),
                                render.context_line(r)))


def cmd_show(args, root):
    r = store.find(store.load(root) + store.load_archive(root), args.id)
    if not r:
        sys.exit("nsit: no rule " + args.id)
    print(json.dumps(r, indent=2, ensure_ascii=False))


def cmd_for(args, root):
    rules = [r for r in store.load(root) if r.get("status") == "active"]
    if args.what == "path":
        rel = scope.relpath(args.value, root)
        hits = [r for r in rules if store.is_global(r) or scope.applies_to_path(r, rel)]
    else:
        hits = [r for r in rules if store.is_global(r) or scope.applies_to_prompt(r, args.value)]
    for r in hits:
        print(render.context_line(r))


def cmd_check(args, root):
    for r in store.load(root):
        e = expiry.check_expiry(root, r)
        s = expiry.check_stale(root, r)
        if e or s:
            print("%s: %s" % (r["id"], "ended: " + e if e else "stale: " + s))


def cmd_render(args, root):
    changed = render.write_claude_md(root, store.load(root))
    print("CLAUDE.md block %s" % ("updated" if changed else "already up to date"))


def _rule_opts(p, text_required=True):
    if text_required:
        p.add_argument("text", help="the rule, one sentence")
    else:
        p.add_argument("--text")
    p.add_argument("--why", help="the reason behind it (required for new rules)")
    p.add_argument("--why-inferred", action="store_true", help="the reason was inferred, not said")
    p.add_argument("--who", help="who agreed it (default: user, with the git user name)")
    p.add_argument("--quote", help="the words it came from")
    p.add_argument("--path", action="append", help="file glob where it applies (repeatable)")
    p.add_argument("--keyword", action="append", help="task word that brings it up (repeatable)")
    p.add_argument("--tool", action="append", help="tool name it applies to, e.g. Bash (repeatable)")
    p.add_argument("--global", dest="global_", action="store_true", help="applies to the whole project")
    p.add_argument("--until", help="condition that ends it, e.g. 'the redesign branch is merged', '2026-12-31', 'v2.0'")
    p.add_argument("--anchor", action="append", help="file or command it refers to; it goes stale if this disappears")
    p.add_argument("--forbid-command", help="regex: a Bash command that breaks it")
    p.add_argument("--forbid-path", action="append", help="glob: editing these files breaks it")
    p.add_argument("--forbid-content", help="regex: new code that breaks it")
    p.add_argument("--block", action="store_true", help="block from the start instead of reminding")
    p.add_argument("--lesson", action="store_true", help="a lesson learned from a failure")
    p.add_argument("--supersedes", help="id of the rule this replaces")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nsit", description="never-say-it-twice: the project's rule store")
    sub = ap.add_subparsers(dest="cmd", required=True)
    _rule_opts(sub.add_parser("add", help="record a rule or decision"))
    p = sub.add_parser("amend", help="change fields of a rule")
    p.add_argument("id")
    _rule_opts(p, text_required=False)
    p.add_argument("--no-until", action="store_true")
    p.add_argument("--no-forbid", action="store_true")
    p = sub.add_parser("supersede", help="replace a rule with a new one")
    p.add_argument("id")
    _rule_opts(p)
    p = sub.add_parser("retire", help="end a rule (kept in the archive)")
    p.add_argument("id")
    p.add_argument("--reason")
    p = sub.add_parser("drop", help="remove a record that was never a rule")
    p.add_argument("id")
    p = sub.add_parser("list", help="list active rules")
    p.add_argument("--json", action="store_true")
    p.add_argument("--archive", action="store_true")
    p = sub.add_parser("show", help="one rule as JSON")
    p.add_argument("id")
    p = sub.add_parser("for", help="rules that apply to a path or a task")
    p.add_argument("what", choices=["path", "task"])
    p.add_argument("value")
    p = sub.add_parser("restore", help="bring a retired or unused rule back from the archive")
    p.add_argument("id")
    sub.add_parser("check", help="report rules that have ended or gone stale")
    sub.add_parser("render", help="rewrite the CLAUDE.md block")
    args = ap.parse_args(argv)
    root = store.project_root()
    try:
        claudemd.sync_if_changed(root)
        {"add": cmd_add, "amend": cmd_amend, "supersede": cmd_supersede, "retire": cmd_retire, "drop": cmd_drop,
         "restore": cmd_restore,
         "list": cmd_list, "show": cmd_show, "for": cmd_for, "check": cmd_check, "render": cmd_render}[args.cmd](args, root)
    except store.StoreError as e:
        sys.exit("nsit: %s" % e)
