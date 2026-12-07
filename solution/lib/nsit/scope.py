"""Where a rule applies: path globs, prompt keywords, tool names."""
import os
import re

_GLOB_CACHE = {}


def _glob_re(pat):
    if pat in _GLOB_CACHE:
        return _GLOB_CACHE[pat]
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pat.startswith("**", i):
            out += ".*"
            i += 2
        elif pat[i] == "*":
            out += "[^/]*"
            i += 1
        elif pat[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pat[i])
            i += 1
    rx = re.compile(out + r"\Z")
    _GLOB_CACHE[pat] = rx
    return rx


def relpath(path, root):
    if not path:
        return ""
    p = os.path.abspath(os.path.join(root, path)) if not os.path.isabs(path) else os.path.abspath(path)
    try:
        rel = os.path.relpath(p, root)
    except ValueError:
        return p
    return p if rel.startswith("..") else rel


def path_matches(pattern, rel):
    """Gitignore-like: no slash matches any segment, a/b matches from the root, a dir covers its contents."""
    pat = pattern.strip()
    if pat.startswith("./"):
        pat = pat[2:]
    pat = pat.lstrip("/")
    if not pat or not rel:
        return False
    if pat.endswith("/"):
        pat += "**"
    if "/" not in pat:
        segments = rel.split("/")
        return any(_glob_re(pat).match(s) for s in segments)
    if _glob_re(pat).match(rel):
        return True
    # "src/api" (a directory, no glob) covers everything under it
    if not any(c in pat for c in "*?[") and rel.startswith(pat.rstrip("/") + "/"):
        return True
    return bool(_glob_re(pat + "/**").match(rel))


def _words(text):
    return set(re.findall(r"[a-z0-9][a-z0-9_.-]*", (text or "").lower()))


def keyword_matches(keyword, text):
    kw = keyword.lower().strip()
    if not kw:
        return False
    if " " in kw:
        return kw in (text or "").lower()
    words = _words(text)
    if kw in words:
        return True
    # simple plural / -ing / -ed forms: "migration" matches "migrations"
    return any(w.startswith(kw) and len(w) - len(kw) <= 3 for w in words)


def applies_to_path(rule, rel):
    return any(path_matches(p, rel) for p in (rule.get("scope") or {}).get("paths", []))


def applies_to_prompt(rule, prompt):
    s = rule.get("scope") or {}
    if any(keyword_matches(k, prompt) for k in s.get("keywords", [])):
        return True
    # A prompt that names a scoped path also brings the rule in.
    for p in s.get("paths", []):
        base = p.replace("**", "").replace("*", "").strip("/")
        if len(base) >= 3 and base.lower() in (prompt or "").lower():
            return True
    return False


def applies_to_tool(rule, tool):
    return tool in (rule.get("scope") or {}).get("tools", [])
