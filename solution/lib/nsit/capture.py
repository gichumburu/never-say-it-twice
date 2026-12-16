"""Spot decisions in what the person says and turn them into draft rules.

Pure pattern matching, no model call: the same prompt always gives the same
draft, so repeated runs behave the same. Claude fixes what pattern matching
got wrong with `nsit amend`.
"""
import datetime
import os
import re
import subprocess

from . import store
from .redact import redact

_DECISION = [
    r"\b(?:always|never)\b",
    r"\b(?:don'?t|do not|stop|avoid|no more|quit)\s+(?:ever\s+)?(?:use|using|run|running|touch|touching|edit|editing|"
    r"modify|modifying|change|changing|add|adding|commit|committing|call|calling|import|importing|install|installing|"
    r"push|pushing|deploy|deploying|write|writing|put|putting|mock|mocking|delete|deleting|rename|renaming|bump|"
    r"upgrade|downgrade|refactor|create|creating)\b",
    r"\bfrom now on\b",
    r"\bgoing forward\b",
    r"\bwe(?:'ve| have)? (?:agreed|decided|settled on|chose|picked)\b",
    r"\b(?:let'?s|we(?:'ll| will| should| must)) (?:always |only )?(?:use|stick|keep|go with|switch|prefer|run|put|leave)\b",
    r"\b(?:here|in this (?:repo|project|codebase)),? we\b",
    r"\bwe (?:use|run|deploy with|test with|build with)\b",
    r"\binstead of\b",
    r"\bprefer\s+\S+.{0,40}\s+(?:over|to)\b",
    r"\bmake sure (?:to|you|that|we)\b",
    r"\b(?:leave|keep)\s+.{1,80}\s+(?:alone|untouched|as is|as-is|frozen)\b",
    r"\bremember (?:that|to)\b",
    r"\bthe rule is\b",
    r"\buntil\b.{1,80}\b(?:merged|released|ships?|lands?|removed|deleted|gone|done|finished|over)\b",
]
_DECISION_RE = re.compile("|".join(_DECISION), re.I)
# Words that make an instruction lasting rather than about the task at hand.
_LASTING_RE = re.compile(
    r"\b(?:always|never|ever|from now on|going forward|anymore|any more|every time|whenever|each time|in future|"
    r"in this (?:repo|project|codebase)|here we|we (?:always|never|use|don'?t)|our|until|again|policy|convention|rule)\b",
    re.I)
# Signs the person is steering this one reply ("just answer", "don't run anything").
_ONE_OFF_RE = re.compile(
    r"\b(?:just|anything|yet|this time|right now|for this (?:task|one|change|answer)|in (?:this|your) "
    r"(?:answer|reply|response)|only answer|without running)\b", re.I)
_DONT_VERB_RE = re.compile(_DECISION[1], re.I)
# "Don't use lodash" / "Stop adding console.log calls" / "Don't push to main": a convention about a
# specific thing is lasting even without a reason. "Don't run anything" is not.
_DONT_SPECIFIC_RE = re.compile(
    r"\b(?:don'?t|do not|stop|avoid|no more|quit)\s+(?:ever\s+)?(?:use|using|run|running|add|adding|commit|"
    r"committing|call|calling|import|importing|install|installing|push|pushing|deploy|deploying|mock|mocking|put|"
    r"putting|leave|leaving)\s+(?:(?:to|into|on|in|onto)\s+)?(?:(?:the|any|a|an|more|new)\s+)?`?([\w@./:+-]+)`?",
    re.I)
_VAGUE = {"anything", "it", "that", "this", "them", "those", "these", "everything", "something", "any", "more",
          "now", "here", "there", "yet", "stuff", "things", "me", "you", "again", "one", "code", "changes", "files"}
# "When writing migrations, ..." / "For anything about payments, ..." / "In the billing code, ...":
# the lead-in names the kind of task the rule is for.
_SCOPE_LEAD = re.compile(
    r"^\s*(?:(?:when(?:ever)?|while|if)\s+(?:you(?:'re| are)?\s+|we(?:'re| are)?\s+)?(?:writing|working on|"
    r"touching|editing|adding|changing|doing|building|creating|making|handling|dealing with|updating|fixing)\s+"
    r"(?P<a>[^,]{2,60})"
    r"|for\s+(?:anything|everything|any work|work|any tasks?|tasks?|any changes?|changes|code)?\s*(?:about|on|"
    r"involving|related to|touching|in)\s+(?P<b>[^,]{2,60})"
    r"|(?:when(?:ever)?|before|after)\s+(?:you|we)\s+(?P<d>[a-z]+(?:\s+[a-z]+)?)"
    r"|(?:in|inside|within)\s+(?:the\s+|our\s+)?(?P<c>[^,/]{2,40}?)\s+(?:code|module|service|area|package|domain)"
    r"),\s*", re.I)
_GENERIC = {"the", "a", "an", "any", "our", "your", "new", "code", "stuff", "work", "files", "file", "changes",
            "things", "related", "anything", "everything", "tasks", "task", "logic", "parts", "bits"}
_GENERIC_HEAD = {"template", "page", "file", "component", "module", "script", "config", "screen", "view", "form",
                 "endpoint", "handler", "helper", "util", "test", "spec", "style", "layout", "class", "function"}
_QUESTION_START = re.compile(r"^\s*(?:why|how|what|when|where|which|who|can|could|would|does|do you|did|is|are|should i|should we)\b", re.I)
_WHY_SPLIT = re.compile(r"\s*(?:,|;|\s[-–—]+)?\s*\b(because|since|so that|as otherwise|otherwise|due to|the reason is|it'?s because)\b\s*", re.I)
_NEXT_REASON = re.compile(r"^\s*(?:it|that|this|they|those|these|the reason|otherwise|because)\b", re.I)
_LEAD = re.compile(r"^\s*(?:ok(?:ay)?|also|and|btw|by the way|oh|so|note|fyi|hey|please|actually|one more thing|let'?s)[,:!.]?\s+", re.I)

KNOWN_COMMANDS = {
    "npm", "npx", "yarn", "pnpm", "bun", "node", "deno", "pip", "pip3", "pipenv", "poetry", "uv", "python", "python3",
    "pytest", "jest", "vitest", "mocha", "eslint", "prettier", "tsc", "make", "cargo", "go", "docker", "docker-compose",
    "kubectl", "helm", "terraform", "curl", "wget", "sudo", "brew", "apt", "apt-get", "gradle", "mvn", "rake",
    "bundle", "composer", "dotnet", "git", "rm", "sed", "awk", "nodemon", "ts-node", "tsx", "webpack", "vite",
}

_PATH_RE = re.compile(
    r"(?<![\w/.:@-])((?:\.{0,2}/)?[A-Za-z0-9_.@-]+(?:/[A-Za-z0-9_.*@-]+)+/?"
    r"|[A-Za-z0-9_*-]+\.(?:py|js|mjs|cjs|ts|tsx|jsx|go|rb|rs|java|kt|swift|php|cs|md|json|ya?ml|toml|ini|cfg|sql|css|scss|"
    r"html|sh|tf|lock|env\.example|txt))(?![\w/])"
)
_BACKTICK_RE = re.compile(r"`([^`\n]{1,120})`")
_SCRIPT_RE = re.compile(r"\b((?:npm|pnpm|yarn|bun) run [\w:.-]+|(?:pnpm|yarn|bun) [\w:.-]+|make [\w.-]+)\b")
_THING_RE = re.compile(
    r"\b(?:the\s+)?([A-Za-z][\w-]{2,30})\s+(?:page|component|module|service|package|folder|directory|dir|screen|"
    r"endpoint|route|api|table|schema|migration|migrations|tests?|config|controller|model|view|layout|feature)\b",
    re.I,
)
_STOP = {"the", "this", "that", "these", "those", "any", "every", "each", "our", "your", "my", "a", "an", "new", "old",
         "all", "other", "same", "whole", "main", "unit", "test", "tests"}

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def _sentences(text):
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)  # code blocks are not decisions
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


# Blocks that arrive in a message but are not the person speaking: command input and output, pasted
# text, notices and templates the app adds. All are tags with a hyphen or underscore in the name.
_NOT_SPOKEN_RE = re.compile(r"<([a-z]+(?:[-_][a-z0-9]+)+)\b[^>]*>.*?</\1\b[^>]*>", re.S | re.I)
_FENCED_RE = re.compile(r"```.*?(?:```|\Z)", re.S)
_URL_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
# "never" and "always" inside a name, as in never-say-it-twice, are not instructions.
_IN_NAME_RE = re.compile(r"(?<=[-_/.])(?:never|always|ever)\b|\b(?:never|always|ever)(?=[-_/]|\.\w)", re.I)


def own_words(prompt):
    """What the person wrote themselves."""
    return _FENCED_RE.sub("\n", _NOT_SPOKEN_RE.sub("\n", prompt or "")).strip()


def is_decision(sentence, has_reason_after=False):
    s = sentence.strip()
    if not s or s.endswith("?") or (_QUESTION_START.match(s) and not _SCOPE_LEAD.match(s)):
        return False
    if len(s) < 8 or len(s) > 400:
        return False
    # Judge the words, not what is inside links and names.
    s = _IN_NAME_RE.sub("x", _URL_RE.sub("link", s))
    if not _DECISION_RE.search(s):
        return False
    lasting = bool(_LASTING_RE.search(s))
    if _ONE_OFF_RE.search(s) and not lasting:
        return False
    # A bare "don't do X" with nothing that makes it lasting (no always/never/until, no reason)
    # is usually about the current task: only keep it when a reason comes with it.
    only_dont = [p for p in _DECISION if re.search(p, s, re.I)] == [_DECISION[1]]
    if only_dont and not lasting and not _WHY_SPLIT.search(s) and not has_reason_after:
        m = _DONT_SPECIFIC_RE.search(s)
        if not m or m.group(1).lower().strip(".,") in _VAGUE:
            return False
    return True


def topic_keywords(sentence):
    """'When writing database migrations, always ...' -> ['migration']: the task word the rule is for."""
    m = _SCOPE_LEAD.match(sentence)
    if not m:
        return []
    topic = m.group("a") or m.group("b") or m.group("c") or m.group("d") or ""
    words = [w for w in re.findall(r"[a-z][\w-]+", topic.lower()) if w not in _GENERIC]
    if not words:
        return []
    w = words[-1]
    # "invoice templates" is about invoices: a generic last word gives way to the word before it.
    if len(words) > 1 and (w in _GENERIC_HEAD or w[:-1] in _GENERIC_HEAD or w[:-2] in _GENERIC_HEAD):
        w = words[-2]
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    return [w]


def split_why(sentence):
    """'Use pnpm because npm breaks the lockfile' -> ('Use pnpm', 'npm breaks the lockfile')."""
    m = _WHY_SPLIT.search(sentence)
    if not m or m.start() < 4:
        return sentence, None
    rule = sentence[: m.start()].strip(" ,;-")
    why = sentence[m.end():].strip(" .")
    return (rule, why) if why else (sentence, None)


def _used_as_tool(sentence, path):
    return bool(re.search(r"\b(?:with|using|use|run|running|via|through|call|calling|execute)\s+(?:the\s+)?`?"
                          + re.escape(path), sentence, re.I))


_MODAL = re.compile(r"^(?:we|you)\s+(?:should|must|need to|have to|ought to)\s+"
                    r"(?=(?:always|never|not|use|run|avoid|keep|leave|stick|prefer)\b)", re.I)


def _clean(text):
    t = re.sub(r"^[^:`/]{3,40}:\s+(?=\S)", "", text.strip()) if re.match(r"^[^:`/]{3,40}:\s", text.strip()) \
        and not re.match(r"^\s*(?:always|never|don'?t|do not|use|leave|keep)\b", text.strip(), re.I) else text.strip()
    t = _LEAD.sub("", t)
    t = _LEAD.sub("", t)
    t = _MODAL.sub("", t.strip())
    t = re.sub(r"^not\s+", "never ", t, flags=re.I)
    t = t.strip()
    return t[:1].upper() + t[1:] if t else t


def as_glob(root, p):
    """'src/api' (a folder) -> 'src/api/**', so it plainly covers the files inside."""
    if any(c in p for c in "*?[") or not p:
        return p
    bare = p.rstrip("/")
    if p.endswith("/") or os.path.isdir(os.path.join(root, bare)) or "." not in bare.rsplit("/", 1)[-1]:
        return bare + "/**"
    return p


def extract_paths(text):
    found = []
    for b in _BACKTICK_RE.findall(text):
        b = b.strip()
        if "/" in b or re.search(r"\.\w{1,5}$", b):
            if " " not in b and "://" not in b:
                found.append(b)
    for p in _PATH_RE.findall(text):
        if "://" in p or p.startswith("http"):
            continue
        if re.match(r"^\d+(/\d+)+$", p):  # dates like 12/09
            continue
        if p not in found:
            found.append(p)
    out = []
    for p in found:
        p = p[2:] if p.startswith("./") else p
        if p and p not in out:
            out.append(p)
    return out


def extract_anchors(text):
    anchors = list(extract_paths(text))
    for s in _SCRIPT_RE.findall(text):
        if s not in anchors:
            anchors.append(s)
    return anchors


def existing_anchors(root, anchors):
    """Keep only anchors that exist now, so 'stale' later means the code really moved."""
    from .expiry import check_stale
    return [a for a in anchors if not check_stale(root, {"anchors": [a]})]


def _repo_files(root):
    try:
        out = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True, timeout=5)
        if out.returncode == 0:
            return out.stdout.splitlines()
    except Exception:
        pass
    return []


def things(sentence):
    out = []
    for m in _THING_RE.finditer(sentence):
        w = m.group(1).lower()
        if w not in _STOP and w not in out:
            out.append(w)
    return out


def paths_for_things(root, names, limit=4):
    """'the checkout page' -> globs for repo folders/files named like 'checkout'."""
    if not names:
        return []
    files = _repo_files(root)
    globs = []
    for name in names:
        hits = set()
        for f in files:
            parts = f.split("/")
            for i, seg in enumerate(parts):
                stem = seg.split(".")[0].lower()
                if stem in (name, name + "s", name + "es") or \
                        stem.replace("-", "").replace("_", "") == name.replace("-", ""):
                    hits.add("/".join(parts[: i + 1]) + ("/**" if i < len(parts) - 1 else ""))
                    break
        hits = sorted(hits, key=len)
        if 0 < len(hits) <= limit:
            globs += [h for h in hits if h not in globs]
    return globs


def _today():
    return datetime.date.today()


def parse_until(sentence):
    """Return an expires_when condition, or None."""
    s = sentence
    low = s.lower()
    if re.search(r"\b(?:just )?(?:for )?today\b", low) and not re.search(r"\buntil\b", low):
        return {"type": "date", "value": (_today() + datetime.timedelta(days=1)).isoformat(), "text": "today only"}
    if re.search(r"\b(?:for )?this week\b", low):
        return {"type": "date", "value": (_today() + datetime.timedelta(days=7)).isoformat(), "text": "this week"}
    m = re.search(r"\buntil\b\s+(.+?)(?:[.;!,]|\s+because\b|\s+since\b|$)", s, re.I)
    if not m:
        return None
    cond = m.group(1).strip()
    c = cond.lower()
    d = re.search(r"(\d{4}-\d{2}-\d{2})", c)
    if d:
        return {"type": "date", "value": d.group(1), "text": "until " + cond}
    d = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", c)
    if d:
        month, day = _MONTHS[d.group(1)], int(d.group(2))
        year = _today().year
        try:
            when = datetime.date(year, month, day)
            if when < _today() - datetime.timedelta(days=31):
                when = datetime.date(year + 1, month, day)
            return {"type": "date", "value": when.isoformat(), "text": "until " + cond}
        except ValueError:
            pass
    v = re.search(r"\bv?(\d+\.\d+(?:\.\d+)?|\d+)\b", c)
    if v and re.search(r"\b(?:release|version|v\d|ship|tag|bump|upgrade)", c):
        return {"type": "version", "value": v.group(1), "text": "until " + cond}
    g = re.search(r"(?:the\s+)?(.+?)\s+(?:branch\s+|pr\s+|pull request\s+)?(?:is|gets|has been|are|get)\s+merged", c)
    if g or "merged" in c:
        subject = g.group(1) if g else c.replace("merged", "")
        subject = re.sub(r"^(?:the|our|my)\s+", "", subject.strip())
        return {"type": "merged", "value": subject, "text": "until " + cond}
    p = re.search(r"(.+?)\s+(?:is|gets|has been|are)\s+(?:removed|deleted|gone)", c)
    if p:
        paths = extract_paths(cond)
        return {"type": "path_gone", "value": paths[0] if paths else p.group(1).strip(), "text": "until " + cond}
    return {"type": "condition", "value": cond, "text": "until " + cond}


_NOT_SUBCOMMAND = {"from", "for", "now", "here", "there", "anymore", "because", "since", "so", "when", "as", "in", "on",
                   "at", "to", "and", "or", "but", "everywhere", "again", "please", "going", "which", "that", "it",
                   "any", "more", "ever", "too", "instead", "then", "if", "unless", "until", "with", "by", "the",
                   "without", "except", "outside", "inside", "this", "these", "those", "locally", "directly", "yourself"}


def _trim_target(target):
    """'pnpm from' -> 'pnpm', 'npm because' -> 'npm', but keep 'npm test' and 'git push --force'."""
    words = target.strip().rstrip(".,;:").split()
    keep = words[:1]
    if words and words[0].lower() in KNOWN_COMMANDS:
        for w in words[1:]:
            if w.lower().strip(".,") in _NOT_SUBCOMMAND:
                break
            keep.append(w.rstrip(".,"))
    return " ".join(keep)


_POSIX_CLASSES = {
    "space": r"\s", "blank": r" \t", "digit": "0-9", "alpha": "a-zA-Z", "alnum": "a-zA-Z0-9",
    "upper": "A-Z", "lower": "a-z", "word": r"\w", "xdigit": "0-9A-Fa-f",
    "punct": r"!-/:-@\[-`{-~",
}


def python_regex(pat):
    """Turn shell/grep-style regex bits Python doesn't know ([[:space:]], \\< \\>) into Python's own."""
    if not pat:
        return pat
    pat = re.sub(r"\[:(\w+):\]", lambda m: _POSIX_CLASSES.get(m.group(1), m.group(0)), pat)
    return pat.replace(r"\<", r"\b").replace(r"\>", r"\b")


def check_regex(pat, target=None):
    """Return (pattern, problem). The pattern is in Python's form; problem is None if it is usable."""
    pat = python_regex(pat)
    try:
        rx = re.compile(pat)
    except re.error as e:
        return pat, "it is not a valid Python regex (%s)" % e
    if target and not (rx.search(target) or rx.search(target + " x") or rx.search("cd . && " + target)):
        return pat, "it no longer catches `%s` itself, so the rule would stop working" % target
    return pat, None


def _command_rx(cmd):
    words = [re.escape(w) for w in cmd.split()]
    return r"(?:^|[\s;&|(`])" + r"\s+".join(words) + r"(?=\s|$|;|&|\|)"


def parse_forbid(sentence, root):
    """What would count as breaking the rule, if it can be checked mechanically."""
    s = sentence
    forbid = {}
    m = re.search(
        r"\b(?:don'?t|do not|never|stop|avoid|no more)\s+(?:ever\s+)?(?:use|using|run|running|call|calling|install|"
        r"installing|import|importing)\s+`?([A-Za-z0-9@][\w@./:+-]*(?:\s+(?:--?[\w@./:+=-]+|[a-z][\w:.-]*)){0,3})`?",
        s, re.I)
    target = m.group(1) if m else None
    if not target:
        m = re.search(r"\buse\s+.{1,40}?\s+instead of\s+`?([A-Za-z0-9@][\w@./:+-]*(?:\s+(?:--?[\w@./:+=-]+|[a-z][\w:.-]*)){0,3})`?",
                      s, re.I)
        target = m.group(1) if m else None
    if not target:
        # "always use pnpm, never npm" / "use pnpm, not npm" / "no npm"
        for m in re.finditer(r"\b(?:never|not|no)\s+`?([A-Za-z0-9@][\w@./:+-]*)`?", s, re.I):
            if m.group(1).lower() in KNOWN_COMMANDS:
                target = m.group(1)
                break
    if not target:
        m = re.search(r"\bprefer\s+`?[\w@./:+-]+`?\s+(?:over|to)\s+`?([A-Za-z0-9@][\w@./:+-]*)`?", s, re.I)
        target = m.group(1) if m else None
    if target:
        target = _trim_target(target)
        head = target.split()[0].lower()
        forbid["target"] = target
        if head in KNOWN_COMMANDS:
            forbid["command"] = _command_rx(target)
        else:
            word = re.escape(target.split()[0])
            forbid["content"] = r"(?<![\w-])" + word + r"(?![\w-])"
            forbid["command"] = r"(?<![\w/-])" + word + r"(?![\w-])"
    if not target:
        m = re.search(r"\b(?:don'?t|do not|never|stop|avoid|no more)\s+(?:ever\s+)?(?:add|adding|put|putting|"
                      r"leave|leaving|commit|committing)\s+(?:(?:any|more|new)\s+)?`?([A-Za-z_$][\w$.]*[\w$])`?", s, re.I)
        if m and m.group(1).lower() not in _VAGUE:
            forbid["target"] = m.group(1)
            forbid["content"] = r"(?<![\w$.])" + re.escape(m.group(1)) + r"(?![\w$])"
    touch = re.search(r"\b(?:don'?t|do not|never|stop)\s+(?:ever\s+)?(?:touch|edit|modify|change|delete|rename|refactor)\b", s, re.I) \
        or re.search(r"\b(?:leave|keep)\s+.{1,80}\s+(?:alone|untouched|as is|as-is|frozen)\b", s, re.I)
    if touch:
        paths = [as_glob(root, p) for p in extract_paths(s)] or paths_for_things(root, things(s))
        if paths:
            forbid["paths"] = paths
    return forbid or None


_COMPOUND_RE = re.compile(
    r"^(?P<pos>.*?\b(?:always|use|prefer|run|stick (?:to|with)|go with)\b.*?)\s*(?:,|;|\s-+)\s*(?:and\s+|but\s+)?"
    r"(?P<neg>(?:never|not|no|don'?t|do not)\b.+)$", re.I)
_VERB_RE = re.compile(r"\b(use|run|call|install|import|add|prefer)\b", re.I)


def split_compound(sentence):
    """'Always use pnpm, never npm, because X' -> ['Always use pnpm because X', 'Never use npm because X'].

    Each half can then be replaced or retired on its own.
    """
    text, why = split_why(sentence)
    m = _COMPOUND_RE.match(text.strip().rstrip("."))
    if not m:
        return [sentence]
    pos, neg = m.group("pos").strip(), m.group("neg").strip().rstrip(".,")
    if len(pos.split()) < 2 or len(neg.split()) < 2 or "until" in neg.lower():
        return [sentence]
    # "never npm" / "not npm" -> "Never use npm", borrowing the verb from the first half.
    nm = re.match(r"^(?:never|not|no)\s+(?!(?:use|using|run|running|call|install|import|add|touch|edit|commit|push)\b)(.+)$",
                  neg, re.I)
    if nm:
        verb = _VERB_RE.search(pos)
        neg = "never %s %s" % (verb.group(1).lower() if verb and verb.group(1).lower() != "prefer" else "use", nm.group(1))
    elif re.match(r"^(?:not|no)\s+", neg, re.I):
        neg = re.sub(r"^(?:not|no)\s+", "never ", neg, flags=re.I)
    tail = (" because " + why) if why else ""
    return [pos + tail, neg + tail]


def draft_from_sentence(sentence, next_sentence, root, session_id, who, quote=None):
    text, why = split_why(sentence)
    why_source = "stated"
    if not why:
        # "Leave X alone until the redesign is merged, Ana is rewriting it."
        m = re.search(r"\buntil\b[^,]+,\s*(?!and\b|or\b|but\b|then\b)([A-Za-z][^,]*\b(?:is|are|was|were|has|have|will|keeps?|breaks?|needs?)\b[^,]*)$",
                      sentence.rstrip(" ."), re.I)
        if m:
            why = m.group(1).strip()
            text = sentence[: m.start(1)].rstrip(" ,")
    if not why and next_sentence and _NEXT_REASON.match(next_sentence) and not is_decision(next_sentence):
        why = next_sentence.strip()
    if not why:
        why = "Not stated by the user."
        why_source = "not_stated"
    text = _clean(text)
    found = extract_paths(sentence)
    tools = [p for p in found if _used_as_tool(sentence, p)]
    paths = [as_glob(root, p) for p in found if p not in tools]
    keywords = []
    topic = topic_keywords(sentence) if not paths else []
    if topic:
        # A rule for a kind of task: shown when a prompt is about it, and on edits to matching files.
        keywords = topic
        paths = paths_for_things(root, topic)
    elif not paths and not tools:
        names = things(sentence)
        paths = paths_for_things(root, names)
        keywords = names if not paths else []
    forbid = parse_forbid(sentence, root)
    # A "leave X alone" rule is scoped to X; a "never use npm" rule is project-wide.
    scope_paths = paths if not (forbid and "command" in forbid and not forbid.get("paths")) else []
    scope = {"paths": scope_paths, "keywords": keywords if (topic or scope_paths == []) and not forbid else [],
             "tools": []}
    if forbid and forbid.get("paths"):
        scope["paths"] = forbid["paths"]
    rule = store.make_rule(
        text=text,
        why=why,
        why_source=why_source,
        who=who,
        source={"origin": "prompt", "session": session_id, "quote": redact(quote or sentence)[:300]},
        scope=scope,
        expires_when=parse_until(sentence),
        anchors=existing_anchors(root, extract_anchors(sentence)),
        forbid=forbid,
    )
    return rule


def drafts_from_prompt(prompt, root, session_id):
    who_name = store.git_user(root)
    who = "user" + (" (%s)" % who_name if who_name else "")
    sents = _sentences(prompt)
    out = []
    for i, s in enumerate(sents):
        nxt = sents[i + 1] if i + 1 < len(sents) else None
        reason_next = bool(nxt and _NEXT_REASON.match(nxt) and not is_decision(nxt))
        if is_decision(s, has_reason_after=reason_next):
            for part in split_compound(s):
                try:
                    out.append(draft_from_sentence(part, nxt, root, session_id, who, quote=s))
                except store.StoreError:
                    continue
    return out
