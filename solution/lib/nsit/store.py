"""The rule store: .nsit/rules.jsonl (active) and .nsit/archive.jsonl (retired).

One JSON object per line. Every write goes through redact_obj and an atomic
rename under a lock, so parallel hooks can't corrupt the file.
"""
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import subprocess

from .redact import redact, redact_obj

STORE_DIR = ".nsit"
RULES = "rules.jsonl"
ARCHIVE = "archive.jsonl"
STATE = "state"

REQUIRED = ("id", "text", "why", "who", "when", "source", "scope")
KINDS = ("rule", "lesson")


class StoreError(Exception):
    pass


# ---------------------------------------------------------------- locations

def project_root(start=None):
    """The project this store belongs to.

    Hooks get CLAUDE_PROJECT_DIR. The CLI (run by Claude through Bash) does not,
    so it walks up from the cwd to the nearest .nsit/ or git root.
    """
    for var in ("NSIT_PROJECT_DIR", "CLAUDE_PROJECT_DIR"):
        if os.environ.get(var):
            return os.path.abspath(os.environ[var])
    cur = os.path.abspath(start or os.getcwd())
    probe = cur
    while True:
        if os.path.isdir(os.path.join(probe, STORE_DIR)):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        top = subprocess.run(
            ["git", "-C", cur, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5,
        )
        if top.returncode == 0 and top.stdout.strip():
            return top.stdout.strip()
    except Exception:
        pass
    return cur


def store_dir(root):
    return os.path.join(root, STORE_DIR)


def state_dir(root):
    d = os.path.join(store_dir(root), STATE)
    os.makedirs(d, exist_ok=True)
    return d


def ensure_store(root):
    d = store_dir(root)
    os.makedirs(d, exist_ok=True)
    gi = os.path.join(d, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w") as f:
            f.write("# never-say-it-twice: per-session scratch, safe to delete\nstate/\n")
    return d


# ---------------------------------------------------------------- io

@contextlib.contextmanager
def locked(root):
    ensure_store(root)
    lock_path = os.path.join(state_dir(root), ".lock")
    with open(lock_path, "a") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def _read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def _write_jsonl(path, items):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(redact_obj(it), ensure_ascii=False, sort_keys=False) + "\n")
    os.replace(tmp, path)


def load(root):
    return _read_jsonl(os.path.join(store_dir(root), RULES))


def load_archive(root):
    return _read_jsonl(os.path.join(store_dir(root), ARCHIVE))


def save(root, rules):
    ensure_store(root)
    rules = sorted(rules, key=lambda r: (r.get("when", ""), r["id"]))
    _write_jsonl(os.path.join(store_dir(root), RULES), rules)


def append_archive(root, items):
    ensure_store(root)
    arch = load_archive(root) + list(items)
    _write_jsonl(os.path.join(store_dir(root), ARCHIVE), arch)


# ---------------------------------------------------------------- rules

def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_text(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    return t.rstrip(" .")


def rule_id(text):
    """Stable id from the text, so the same decision gets the same id every run."""
    key = re.sub(r"[^a-z0-9]+", " ", normalize_text(text).lower()).strip()
    return "r-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:7]


def empty_scope():
    return {"paths": [], "keywords": [], "tools": []}


def is_global(rule):
    s = rule.get("scope") or {}
    return not (s.get("paths") or s.get("keywords") or s.get("tools"))


def git_user(root):
    try:
        out = subprocess.run(["git", "-C", root, "config", "user.name"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None
    except Exception:
        return None


def make_rule(text, why, who, source, scope=None, kind="rule", why_source="stated", **extra):
    text = normalize_text(redact(text))
    if not text:
        raise StoreError("a rule needs text")
    if not why or not str(why).strip():
        raise StoreError("a rule needs a why: the reason it exists (use --why)")
    rule = {
        "id": rule_id(text),
        "kind": kind,
        "text": text,
        "why": normalize_text(why),
        "why_source": why_source,
        "who": who,
        "when": extra.pop("when", None) or now_iso(),
        "source": source,
        "scope": scope or empty_scope(),
        "expires_when": extra.pop("expires_when", None),
        "anchors": extra.pop("anchors", []),
        "supersedes": extra.pop("supersedes", None),
        "violations": 0,
        "enforcement": extra.pop("enforcement", "remind"),
        "forbid": extra.pop("forbid", None),
        "status": extra.pop("status", "active"),
    }
    rule.update(extra)
    validate(rule)
    return rule


def validate(rule):
    missing = [k for k in REQUIRED if not rule.get(k) and rule.get(k) != {}]
    if missing:
        raise StoreError("missing required field(s): " + ", ".join(missing))
    if rule.get("kind") not in KINDS:
        raise StoreError("kind must be one of " + ", ".join(KINDS))
    if rule.get("enforcement") not in ("remind", "block"):
        raise StoreError("enforcement must be remind or block")
    src = rule.get("source") or {}
    if not isinstance(src, dict) or not src.get("origin"):
        raise StoreError("source needs an origin (prompt, cli, claude.md, failure)")


def find(rules, rid):
    for r in rules:
        if r["id"] == rid or r["id"].startswith(rid):
            return r
    return None


def upsert(root, rule):
    """Add a rule. An identical rule (same id) is merged, never duplicated.

    If rule['supersedes'] names an active rule, that rule moves to the archive.
    Returns (rule, created: bool, retired: list).
    """
    validate(rule)
    with locked(root):
        rules = load(root)
        retired = []
        old_id = rule.get("supersedes")
        if old_id:
            old = find(rules, old_id)
            if old and old["id"] != rule["id"]:
                rules = [r for r in rules if r["id"] != old["id"]]
                old = dict(old, status="superseded", retired_reason="superseded by " + rule["id"],
                           retired_when=now_iso())
                retired.append(old)
                rule["supersedes"] = old["id"]
        existing = find(rules, rule["id"])
        created = existing is None
        if existing:
            # Same decision said again: keep the first record, fill gaps from the new one.
            for k, v in rule.items():
                if k in ("id", "when", "violations"):
                    continue
                if k == "why" and existing.get("why_source") != "stated" and rule.get("why_source") == "stated":
                    existing["why"], existing["why_source"] = v, "stated"
                elif k == "scope":
                    for sk in ("paths", "keywords", "tools"):
                        merged = list(existing["scope"].get(sk, []))
                        merged += [x for x in v.get(sk, []) if x not in merged]
                        existing["scope"][sk] = merged
                elif not existing.get(k) and v:
                    existing[k] = v
            rule = existing
        else:
            rules.append(rule)
        save(root, rules)
        if retired:
            append_archive(root, retired)
    return rule, created, retired


def update(root, rid, fn):
    """Apply fn(rule) to one rule under the lock. Returns the updated rule."""
    with locked(root):
        rules = load(root)
        r = find(rules, rid)
        if not r:
            raise StoreError("no active rule " + rid)
        fn(r)
        validate(r)
        save(root, rules)
        return r


def retire(root, rid, reason, status="retired"):
    with locked(root):
        rules = load(root)
        r = find(rules, rid)
        if not r:
            raise StoreError("no active rule " + rid)
        rules = [x for x in rules if x["id"] != r["id"]]
        r = dict(r, status=status, retired_reason=reason, retired_when=now_iso())
        save(root, rules)
        append_archive(root, [r])
        return r


def reinstate(root, ended):
    """Bring back the rule that `ended` replaced, now that `ended` is gone. Returns the rules brought back."""
    old_id = ended.get("supersedes")
    if not old_id:
        return []
    with locked(root):
        arch = load_archive(root)
        idx = [i for i, a in enumerate(arch) if a["id"] == old_id and a.get("status") == "superseded"
               and a.get("retired_reason") == "superseded by " + ended["id"]]
        if not idx or find(load(root), old_id):
            return []
        r = dict(arch[idx[-1]])
        for k in ("retired_reason", "retired_when", "stale_reason"):
            r.pop(k, None)
        r.update(status="active", idle_sessions=0, restored_when=now_iso())
        validate(r)
        save(root, load(root) + [r])
        del arch[idx[-1]]
        _write_jsonl(os.path.join(store_dir(root), ARCHIVE), arch)
        return [r]


def mark_used(root, ids):
    """A rule came up (shown for its files or task): it still matters."""
    ids = set(ids or [])
    if not ids:
        return
    with locked(root):
        rules = load(root)
        hit = [r for r in rules if r["id"] in ids]
        for r in hit:
            r["uses"] = int(r.get("uses") or 0) + 1
            r["last_used"] = now_iso()
            r["idle_sessions"] = 0
        if hit:
            save(root, rules)


def restore(root, rid):
    """Bring an archived rule back (the newest archive entry with that id)."""
    with locked(root):
        arch = load_archive(root)
        idx = [i for i, a in enumerate(arch) if a["id"] == rid]
        if not idx:
            raise StoreError("no archived rule " + rid)
        if find(load(root), rid):
            raise StoreError(rid + " is already active")
        r = dict(arch[idx[-1]])
        if r.get("status") == "superseded":
            raise StoreError("%s was replaced by a newer rule; to go back, use nsit supersede on that rule" % rid)
        for k in ("retired_reason", "retired_when", "supersedes", "stale_reason"):
            r.pop(k, None)
        r.update(status="active", idle_sessions=0, restored_when=now_iso())
        validate(r)
        save(root, load(root) + [r])
        del arch[idx[-1]]
        _write_jsonl(os.path.join(store_dir(root), ARCHIVE), arch)
        return r


def drop(root, rid):
    """Remove a draft that was never a rule (a false positive). Not archived."""
    with locked(root):
        rules = load(root)
        r = find(rules, rid)
        if not r:
            raise StoreError("no active rule " + rid)
        save(root, [x for x in rules if x["id"] != r["id"]])
        return r


# ---------------------------------------------------------------- session state

def _state_file(root, name):
    return os.path.join(state_dir(root), name)


def read_state(root, name, default=None):
    p = _state_file(root, name)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_state(root, name, value):
    p = _state_file(root, name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(redact_obj(value), f)
    os.replace(tmp, p)


def read_json(root, name, default=None):
    """A small JSON file kept in .nsit/ itself (persisted, unlike state/)."""
    try:
        with open(os.path.join(store_dir(root), name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(root, name, value):
    ensure_store(root)
    p = os.path.join(store_dir(root), name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(redact_obj(value), f, indent=1)
        f.write("\n")
    os.replace(tmp, p)


def current_session(root):
    return (read_state(root, "session.json", {}) or {}).get("session_id")
