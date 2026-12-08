"""Decide whether a rule has stopped applying.

expires_when: the condition the person gave ("until the redesign is merged").
anchors: files and commands the rule mentions; if they vanish, the rule is stale.
"""
import datetime
import json
import os
import re
import subprocess


def _git(root, *args):
    try:
        out = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=10)
        return out.stdout if out.returncode == 0 else ""
    except Exception:
        return ""


def default_branch(root):
    ref = _git(root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD").strip()
    if ref:
        return ref.rsplit("/", 1)[-1]
    for b in ("main", "master", "trunk", "develop"):
        if _git(root, "rev-parse", "--verify", "--quiet", b).strip():
            return b
    return None


def _words(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in {"the", "a", "an", "our", "pr", "branch", "into", "main", "master"}]


def merged_evidence(root, subject, since=None):
    """True if a branch or merge commit matching `subject` is merged into the default branch."""
    words = _words(subject)
    if not words:
        return None
    base = default_branch(root)
    if not base:
        return None
    merged = [b.strip(" *+").strip() for b in _git(root, "branch", "-a", "--merged", base).splitlines()]
    for b in merged:
        name = b.rsplit("/", 1)[-1].lower() if "/" in b else b.lower()
        full = b.lower()
        if name in (base, "head") or "->" in b:
            continue
        if all(w in full for w in words):
            return "branch %s is merged into %s" % (b, base)
    log = _git(root, "log", base, "--merges", "--format=%s", "-n", "300").lower()
    for line in log.splitlines():
        if all(w in line for w in words):
            return "merge commit on %s: %s" % (base, line.strip()[:120])
    # Squash or rebase merges leave no merge commit, and the branch is often deleted. Accept a commit
    # made after the rule whose subject names it and looks like a merged PR: "Redesign checkout (#12)".
    args = ["log", base, "--no-merges", "--format=%s", "-n", "300"]
    if since:
        args.insert(2, "--since=" + since)
    for line in _git(root, *args).lower().splitlines():
        if all(w in line for w in words) and re.search(r"\(#\d+\)\s*$|\bmerge[sd]?\b|\bsquash", line):
            return "merged into %s as: %s" % (base, line.strip()[:120])
    return None


def _vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def project_version(root):
    for name, rx in (("package.json", None), ("pyproject.toml", r'^version\s*=\s*"([^"]+)"'),
                     ("Cargo.toml", r'^version\s*=\s*"([^"]+)"'), ("VERSION", r"^(\S+)")):
        p = os.path.join(root, name)
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                body = f.read()
            if name == "package.json":
                v = json.loads(body).get("version")
                if v:
                    return v
            else:
                m = re.search(rx, body, re.M)
                if m:
                    return m.group(1)
        except Exception:
            continue
    tags = _git(root, "tag", "--list", "--sort=-v:refname").split()
    return tags[0] if tags else None


def check_expiry(root, rule, today=None):
    """Return a reason string if the rule's own end condition is met, else None."""
    cond = rule.get("expires_when")
    if not cond:
        return None
    t = cond.get("type")
    v = str(cond.get("value") or "")
    today = today or datetime.date.today()
    if t == "date":
        try:
            if today >= datetime.date.fromisoformat(v[:10]):
                return "date %s reached" % v[:10]
        except ValueError:
            return None
    elif t == "merged":
        return merged_evidence(root, v, since=rule.get("when"))
    elif t == "path_gone":
        if v and not os.path.exists(os.path.join(root, v)):
            return "%s no longer exists" % v
    elif t == "version":
        cur = project_version(root)
        if cur and _vtuple(cur) >= _vtuple(v):
            return "project version is now %s (>= %s)" % (cur, v)
    elif t == "tag":
        if v and v in _git(root, "tag", "--list").split():
            return "tag %s exists" % v
    return None


def _script_exists(root, anchor):
    m = re.match(r"(?:npm|pnpm|yarn|bun)(?: run)? ([\w:.-]+)$", anchor)
    if m:
        script = m.group(1)
        if script in ("install", "i", "add", "test", "start", "exec", "dlx", "x"):
            return True
        try:
            with open(os.path.join(root, "package.json"), encoding="utf-8") as f:
                return script in (json.load(f).get("scripts") or {})
        except Exception:
            return True  # can't tell: don't call it stale
    m = re.match(r"make ([\w.-]+)$", anchor)
    if m:
        try:
            with open(os.path.join(root, "Makefile"), encoding="utf-8") as f:
                return re.search(r"^%s\s*:" % re.escape(m.group(1)), f.read(), re.M) is not None
        except Exception:
            return True
    return True


def check_stale(root, rule):
    """Return a reason if something the rule refers to has gone (the code moved)."""
    missing = []
    for a in rule.get("anchors") or []:
        if re.match(r"^(?:npm|pnpm|yarn|bun|make)\b", a):
            if not _script_exists(root, a):
                missing.append(a)
            continue
        if any(ch in a for ch in "*?"):
            continue
        if not os.path.exists(os.path.join(root, a.rstrip("/"))):
            missing.append(a)
    if missing:
        return "refers to %s, which no longer exist%s" % (", ".join(missing), "s" if len(missing) == 1 else "")
    return None
