"""Lines a person wrote in CLAUDE.md take part in the store.

Rule-like lines (bullets and imperative sentences outside code blocks, comments
and our own managed block) are imported as rules with origin "claude.md". The
line stays the single copy: it is never repeated in the managed block. When a
newer rule replaces one, the line is rewritten in place; when one ends, the line
is removed; exact duplicates are removed.
"""
import datetime
import os
import re
import subprocess

from . import capture, store
from .redact import redact

FILE = "CLAUDE.md"
_BULLET_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)(.*\S)\s*$")
_IMPERATIVE_RE = re.compile(
    r"^(?:always|never|don'?t|do not|use|run|prefer|avoid|keep|make sure|ensure|put|write|add|test|check|"
    r"call|import|commit|push|deploy|build|install|leave|stick|only|no|must|should|follow|name|place|store)\b", re.I)
_WHY_SUFFIX_RE = re.compile(r"\.?\s+Why:\s+.*$")


def path(root):
    return os.path.join(root, FILE)


def _read(root):
    try:
        with open(path(root), encoding="utf-8") as f:
            return f.read().split("\n")
    except FileNotFoundError:
        return None


def _write(root, lines):
    body = "\n".join(lines)
    body = re.sub(r"\n{3,}", "\n\n", body)
    tmp = path(root) + ".nsit.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    os.replace(tmp, path(root))


def line_text(raw):
    """The rule a line states, without bullet, markup or a trailing 'Why: ...'."""
    m = _BULLET_RE.match(raw)
    t = m.group(2) if m else raw.strip()
    t = re.sub(r"^\*\*([^*]+)\*\*:?\s*", r"\1: ", t)  # **Bold**: lead-ins
    t = _WHY_SUFFIX_RE.sub("", t)
    return store.normalize_text(t)


def is_rule_line(raw):
    m = _BULLET_RE.match(raw)
    text = (m.group(2) if m else raw).strip()
    if not text or text.startswith(("#", "|", ">", "<", "```")) or len(text) > 300 or len(text) < 8:
        return False
    if text.endswith(":"):  # a lead-in to a list, not a rule
        return False
    plain = re.sub(r"^\*\*[^*]+\*\*:?\s*", "", text)
    return capture.is_decision(plain) or bool(_IMPERATIVE_RE.match(plain))


def parse(root):
    """[(index, raw_line, text)] for rule-like lines a person wrote."""
    lines = _read(root)
    if lines is None:
        return []
    out, in_code, in_comment, in_block, in_tag = [], False, False, False, None
    for i, raw in enumerate(lines):
        s = raw.strip()
        if s.startswith("<!-- nsit:begin"):
            in_block = True
            continue
        if in_block:
            if s.startswith("<!-- nsit:end"):
                in_block = False
            continue
        if s.startswith("```") or s.startswith("~~~"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if in_comment or s.startswith("<!--"):
            in_comment = "-->" not in s
            continue
        # Blocks wrapped in custom tags (e.g. <work-log>) belong to someone else's tooling.
        if in_tag:
            if s.startswith("</%s>" % in_tag):
                in_tag = None
            continue
        t = re.match(r"^<([a-z][\w-]*)>\s*$", s)
        if t:
            in_tag = t.group(1)
            continue
        if is_rule_line(raw):
            out.append((i, raw, line_text(raw)))
    return out


def _blame(root):
    """{line_index: (author, iso_time)} from git blame, if CLAUDE.md is tracked."""
    try:
        out = subprocess.run(["git", "-C", root, "blame", "--line-porcelain", "--", FILE],
                             capture_output=True, text=True, timeout=10)
    except Exception:
        return {}
    if out.returncode != 0:
        return {}
    res, author, when, lineno = {}, None, None, None
    for line in out.stdout.splitlines():
        if re.match(r"^[0-9a-f]{40} ", line):
            lineno = int(line.split()[2]) - 1
        elif line.startswith("author "):
            author = line[7:]
        elif line.startswith("author-time "):
            when = datetime.datetime.fromtimestamp(int(line[12:]), datetime.timezone.utc) \
                .replace(microsecond=0).isoformat().replace("+00:00", "Z")
        elif line.startswith("\t") and lineno is not None:
            res[lineno] = (author, when)
    return res


def _imported_rule(root, idx, raw, text, blame):
    author, when = blame.get(idx, (None, None))
    if author in (None, "Not Committed Yet"):
        author, when = None, None
    rule_part, why = capture.split_why(text)
    why_source = "stated" if why else "claude_md"
    return store.make_rule(
        text=rule_part,
        why=why or "Written in the project's CLAUDE.md",
        why_source=why_source,
        who=("%s (in CLAUDE.md)" % author) if author else "the project's CLAUDE.md",
        when=when or store.now_iso(),
        source={"origin": "claude.md", "file": FILE, "line": idx + 1, "quote": redact(raw.strip())[:300]},
        scope=store.empty_scope(),
        expires_when=capture.parse_until(text),
        anchors=capture.existing_anchors(root, capture.extract_anchors(text)),
        forbid=capture.parse_forbid(text, root),
    )


IGNORE = "ignore.json"


def ignored(root):
    return set(store.read_json(root, IGNORE, []) or [])


def ignore(root, rid):
    """A CLAUDE.md line that is not really a rule: don't import it again."""
    store.write_json(root, IGNORE, sorted(ignored(root) | {rid}))


def sync_if_changed(root):
    """Cheap check for hooks that run often: sync only when CLAUDE.md changed."""
    try:
        mtime = os.path.getmtime(path(root))
    except OSError:
        mtime = None
    last = (store.read_state(root, "claudemd.json", {}) or {}).get("mtime")
    if mtime == last:
        return None
    rep = sync(root)
    try:
        mtime = os.path.getmtime(path(root))
    except OSError:
        mtime = None
    store.write_state(root, "claudemd.json", {"mtime": mtime})
    return rep


def lives_in_claude_md(rule):
    return (rule.get("source") or {}).get("origin") == "claude.md" or rule.get("placed") == FILE


def sync(root):
    """Bring the store in line with CLAUDE.md. Returns a short report dict."""
    report = {"imported": [], "removed_duplicates": [], "gone": []}
    lines = _read(root)
    if lines is None:
        lines = []
    parsed = parse(root)
    # 1. Exact duplicates among the person's lines: keep the first.
    seen, drop = {}, []
    for idx, raw, text in parsed:
        rid = store.rule_id(capture.split_why(text)[0])
        if rid in seen:
            drop.append(idx)
            report["removed_duplicates"].append(text)
        else:
            seen[rid] = (idx, raw, text)
    if drop:
        lines = [l for i, l in enumerate(lines) if i not in set(drop)]
        _write(root, lines)
        parsed = parse(root)
    blame = _blame(root)
    present = set()
    skip = ignored(root)
    for idx, raw, text in parsed:
        try:
            rule = _imported_rule(root, idx, raw, text, blame)
        except store.StoreError:
            continue
        if rule["id"] in skip:
            continue
        present.add(rule["id"])
        existing = store.find(store.load(root), rule["id"])
        if existing:
            if existing.get("source", {}).get("origin") == "claude.md" and existing["source"].get("line") != idx + 1:
                store.update(root, existing["id"], lambda r, n=idx + 1: r["source"].update(line=n))
            elif existing.get("source", {}).get("origin") != "claude.md" and existing.get("placed") != FILE:
                # The same rule was recorded elsewhere; the CLAUDE.md line is now its only copy.
                store.update(root, existing["id"], lambda r: r.update(placed=FILE))
            continue
        store.upsert(root, rule)
        report["imported"].append(rule["id"])
    # 2. Lines the person deleted or rewrote: their old records end.
    for r in store.load(root):
        if lives_in_claude_md(r) and r["id"] not in present:
            store.retire(root, r["id"], "line no longer in CLAUDE.md", status="removed")
            report["gone"].append(r["id"])
    return report


def _find_line(root, rule):
    for idx, raw, text in parse(root):
        if store.rule_id(capture.split_why(text)[0]) == rule["id"]:
            return idx, raw
    return None, None


def written_line(rule, prefix="- "):
    line = prefix + rule["text"].rstrip(".")
    if rule.get("why") and rule.get("why_source") == "stated":
        line += ". Why: " + rule["why"].rstrip(".")
    return line + "."


def replace(root, old_rule, new_rule):
    """Rewrite the old rule's line in place with the new rule. Returns True if a line changed."""
    idx, raw = _find_line(root, old_rule)
    if idx is None:
        return False
    lines = _read(root)
    m = _BULLET_RE.match(raw)
    lines[idx] = written_line(new_rule, m.group(1) if m else "- ")
    _write(root, lines)
    store.update(root, new_rule["id"], lambda r: r.update(placed=FILE))
    return True


def remove(root, rule):
    """Delete the rule's line (it ended). Returns True if a line was removed."""
    idx, _ = _find_line(root, rule)
    if idx is None:
        return False
    lines = _read(root)
    del lines[idx]
    _write(root, lines)
    return True


def after_retire(root, retired, new_rule=None):
    """Keep CLAUDE.md in step after rules were retired or replaced."""
    changed = []
    for old in retired:
        if not lives_in_claude_md(old):
            continue
        if new_rule is not None and replace(root, old, new_rule):
            changed.append(("replaced", old["id"], new_rule["id"]))
        elif remove(root, old):
            changed.append(("removed", old["id"], None))
    return changed


def after_end(root, ended):
    """A temporary rule ended, or a rule was dropped: what it replaced applies again.

    Returns (rules brought back, changes made to CLAUDE.md).
    """
    back = store.reinstate(root, ended)
    for old in back:
        if lives_in_claude_md(old) and _find_line(root, old)[0] is None and not replace(root, ended, old):
            _write(root, (_read(root) or []) + [written_line(old)])
    return back, after_retire(root, [ended])
