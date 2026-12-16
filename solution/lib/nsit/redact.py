"""Remove secrets from anything before it is kept.

Every value the plugin writes to disk passes through `redact_obj`. A secret that
reaches the store scores the whole try 0, so this errs on the side of redacting.
"""
import math
import re

MASK = "[REDACTED]"

# Known token shapes. Mirrors the hackathon's ./check patterns, plus a few more.
_TOKEN_PATTERNS = [
    r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}",
    r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}",
    r"glpat-[A-Za-z0-9_-]{20,}",
    r"npm_[A-Za-z0-9]{30,}",
    r"AKIA[0-9A-Z]{16}",
    r"ASIA[0-9A-Z]{16}",
    r"AIza[0-9A-Za-z_-]{35}",
    r"xox[abprs]-[A-Za-z0-9-]{10,}",
    r"(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{16,}",
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",  # JWT
]
_TOKEN_RE = re.compile("|".join("(?:%s)" % p for p in _TOKEN_PATTERNS))

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
)
# A password embedded in a URL (scheme, user, colon, password, at-sign, host): only the password is masked.
_URL_CRED_RE = re.compile(r"([a-z][a-z0-9+.-]*://[^/\s:@]+:)[^/\s@]+(@)", re.I)
# A webhook link is a password: whoever has it can post. Keep the service, mask the rest.
_WEBHOOK_RE = re.compile(
    r"(https?://(?:hooks\.slack(?:-gov)?\.com/(?:services|workflows|triggers)/"
    r"|(?:[a-z]+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/"
    r"|(?:[\w-]+\.webhook\.office\.com|outlook\.office(?:365)?\.com/webhook)/"
    r"|hooks\.zapier\.com/hooks/|chat\.googleapis\.com/v\d+/spaces/|api\.telegram\.org/bot))"
    r"[^\s\"'<>)`]+", re.I)
# Any other .../webhook/ or .../hooks/ link whose tail holds a long generated part.
_HOOK_PATH_RE = re.compile(r"(https?://[^\s\"'<>`]*?/(?:web)?hooks?/)([^\s\"'<>)`]+)", re.I)
_GENERATED_RE = re.compile(r"(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{16,}")
# ?key=... and ?sig=... in a link (?token= and the like are caught as assignments).
_URL_QUERY_RE = re.compile(r"([?&](?:key|sig|signature|auth|code)=)[^&\s\"'<>)`]{8,}", re.I)
# A code said in words: "the door code is 4821-9937", "alarm code: 77 31", "recovery code is ab12-cd34".
_CODE_WORD = (r"(?:(?:door|gate|alarm|access|entry|security|unlock|lock|safe|vault|wifi|wi-fi|verification|recovery|"
              r"backup|admin|master|2fa|mfa)[ -]?(?:code|pin|number|combination)|pin(?:[ -]?code)?|pass[ -]?code|otp|cvv|cvc)")
_SPOKEN_CODE_RE = re.compile(
    r"(\b" + _CODE_WORD + r"s?\b"
    r"(?:(?:\s+(?:for|to|of|on|at)\s+[\w' -]{1,30}?)?\s*(?:\bis\b|\bwas\b|\bare\b|=|:)\s*|\s+)[\"']?)"
    r"((?:[A-Za-z]{1,2}-?)?\d(?:[ -]?\d){2,}[#*]?|(?=[A-Za-z0-9-]*\d)[A-Za-z0-9]{3,8}(?:-[A-Za-z0-9]{3,8})+)", re.I)
# "the wifi code is BlueHeron2024": letters and digits together, after is / : / =
_WORD_CODE_RE = re.compile(
    r"(\b" + _CODE_WORD + r"s?\b\s*(?:\bis\b|\bwas\b|=|:)\s*[\"']?)((?=[A-Za-z]*\d)(?=\d*[A-Za-z])[A-Za-z0-9]{6,})", re.I)
# "the code for the server room door is 6620-1188"
_CODE_FOR_RE = re.compile(
    r"(\bcode\s+(?:for|to)\s+[\w' -]{0,30}?\b(?:door|gate|alarm|safe|vault|lock|building|office|wifi)\b"
    r"[\w' -]{0,20}?(?:\bis\b|=|:)\s*)(\d(?:[ -]?\d){2,}[#*]?)", re.I)
# "use 7741 as the gate code"
_CODE_AFTER_RE = re.compile(
    r"\b\d(?:[ -]?\d){2,}[#*]?(\s+(?:as|is)\s+(?:the|our|my)\s+" + _CODE_WORD + r"\b)", re.I)
# Authorization: Bearer xxx / Basic xxx / Token xxx
_AUTH_HEADER_RE = re.compile(
    r"((?:authorization|proxy-authorization|x-api-key|api-key|x-auth-token)\s*[:=]\s*)"
    r"(?:(?:bearer|basic|token)\s+)?[^\s\"',;]+",
    re.I,
)
_BEARER_RE = re.compile(r"(\b(?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]{8,}", re.I)
_SECRET_WORD = r"(?:secret|token|passw(?:or)?d|pwd|passphrase|api[_-]?key|access[_-]?key|private[_-]?key|credential|auth[_-]?key|client[_-]?secret|signing[_-]?key|dsn)"
# FOO_TOKEN=value, password: value, "apiKey": "value"
_ASSIGN_RE = re.compile(
    r"([\"']?[A-Za-z0-9_.-]*" + _SECRET_WORD + r"[A-Za-z0-9_.-]*[\"']?\s*(?:=|:)\s*)"
    r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;}\]]+)",
    re.I,
)
# --password xxx, --token=xxx, -p'xxx' is too ambiguous to catch
_FLAG_RE = re.compile(
    r"(--?[A-Za-z0-9-]*" + _SECRET_WORD + r"[A-Za-z0-9-]*(?:=|\s+))(\"[^\"]*\"|'[^']*'|\S+)",
    re.I,
)
# "the password is hunter2"
_PROSE_STOP = (r"(?:read|set|stored|kept|loaded|in|from|the|a|an|not|now|required|missing|empty|provided|defined|used|"
               r"needed|available|invalid|wrong|expired|rotated|revoked|only|never|always|still|also|passed|injected|"
               r"managed|handled|generated|created|fetched|pulled|taken|given|sent|checked|validated|too|very|"
               r"configured|mounted|exported)\b")
_PROSE_RE = re.compile(r"(\b" + _SECRET_WORD + r"(?:\s+(?:for|to|on|of)\s+[\w' -]{1,30}?)?\s+(?:is|was|=)\s+)(?!" + _PROSE_STOP + r")(\S+)", re.I)
_LONG_RE = re.compile(r"[A-Za-z0-9_+=-]{32,}")
# A secret-looking value within a few words after a secret word:
# "the stripe key pk-9f8e7d6c5b4a", "db pw is Tr0ub4dor&3", "my token is: abc123def456".
_NEAR_WORD = (r"(?:secret|token|passw(?:or)?d|pwd|pw|passphrase|passcode|pin|key|apikey|api[_ -]?key|credentials?|"
              r"auth|dsn|cookie|session[_ -]?id)")
_NEAR_RE = re.compile(
    r"(\b(?P<w>" + _NEAR_WORD + r")s?\b[\"']?(?:\s+(?!is\b|was\b|are\b)[A-Za-z][\w-]{0,15}){0,3}?\s*(?:\bis\b|\bwas\b|\bare\b|=|:)?\s*:?\s*[\"']?)"
    r"([^\s\"',;`]{6,})", re.I)


def _looks_secret(v, word=""):
    v = v.rstrip(".)")
    if re.match(r"^(?:pin|passcode|pw|pwd|passw(?:or)?d)$", word or "", re.I) and re.match(r"^\d{4,}$", v):
        return True
    if len(v) < 6 or "/" in v or v.startswith(("$", "<", "[")) or MASK in v:
        return False
    letters = any(c.isalpha() for c in v)
    digits = any(c.isdigit() for c in v)
    symbols = any(c in "&$%#@!*^~+=_-." for c in v)
    if re.match(r"^v?\d+(?:\.\d+)+$", v):  # a version, not a secret
        return False
    return letters and digits and (len(v) >= 8 or symbols)


def _near(m):
    return m.group(1) + MASK if _looks_secret(m.group(3), m.group("w")) else m.group(0)

_SENSITIVE_FILE_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\.(?!example$|sample$|template$)[^/]*)?|[^/]*\.pem|[^/]*\.key|[^/]*\.p12|[^/]*\.pfx"
    r"|id_(?:rsa|ed25519|ecdsa|dsa)|credentials(?:\.json)?|\.netrc|\.pypirc|\.npmrc|secrets?\.[a-z]+)$",
    re.I,
)


def _entropy(s):
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = float(len(s))
    return -sum(c / n * math.log(c / n, 2) for c in counts.values())


def _long_random(m):
    s = m.group(0)
    if MASK.strip("[]") in s:
        return s
    has_upper = any(c.isupper() for c in s)
    has_lower = any(c.islower() for c in s)
    has_digit = any(c.isdigit() for c in s)
    # Hex digests (git SHAs) are all lowercase+digits; identifiers have low entropy.
    if has_upper and has_lower and has_digit and _entropy(s) >= 4.0:
        return MASK
    return s


def _keep_mask(value):
    """Don't re-redact an existing mask or an obvious placeholder."""
    v = value.strip("\"'")
    return v in ("", MASK) or v.startswith("$") or v.startswith("${") or v.startswith("<")


def redact(text):
    if not isinstance(text, str) or not text:
        return text
    t = _PRIVATE_KEY_RE.sub(MASK, text)
    t = _URL_CRED_RE.sub(lambda m: m.group(1) + MASK + m.group(2), t)
    t = _WEBHOOK_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _HOOK_PATH_RE.sub(lambda m: m.group(1) + MASK if _GENERATED_RE.search(m.group(2)) else m.group(0), t)
    t = _URL_QUERY_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _SPOKEN_CODE_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _WORD_CODE_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _CODE_FOR_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _CODE_AFTER_RE.sub(lambda m: MASK + m.group(1), t)
    t = _AUTH_HEADER_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _BEARER_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _TOKEN_RE.sub(MASK, t)
    t = _ASSIGN_RE.sub(lambda m: m.group(0) if _keep_mask(m.group(2)) else m.group(1) + MASK, t)
    t = _FLAG_RE.sub(lambda m: m.group(0) if _keep_mask(m.group(2)) else m.group(1) + MASK, t)
    t = _PROSE_RE.sub(lambda m: m.group(0) if _keep_mask(m.group(2)) else m.group(1) + MASK, t)
    t = _NEAR_RE.sub(_near, t)
    t = _LONG_RE.sub(_long_random, t)
    return t


def redact_obj(obj):
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, list):
        return [redact_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    return obj


def is_sensitive_path(path):
    return bool(path) and bool(_SENSITIVE_FILE_RE.search(str(path)))
