"""Keeps vendor-supplied text out of anything a caller can read.

A rejected model call carries the vendor's response body, and that body can hold request
identifiers, upstream URLs, echoed credentials, or an HTML error page from an intermediate proxy.
The exits that surface a failure -- ``tasks.error`` on the task row, the ``event: error`` frame of
a streamed answer, the ``warnings`` column of the published result, and the Webhook payload copied
from those columns -- are fed from the same helpers, so redaction is one rule with a handful of
call sites instead of a filter that has to be remembered per route.

Nothing here is a general-purpose secret scanner. It exists for one shape of input: text a vendor
returned about a call this platform made.
"""

import json
import re

# Long enough to catch a real token, short enough that ordinary words survive.
_BODY_LIMIT = 300

_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Any header- or JSON-shaped credential assignment, whichever name the vendor chose.
    re.compile(
        r"(?i)\b(authorization|proxy-authorization|x-api-key|api[_-]?key|apikey|access[_-]?key"
        r"|secret|token|password)\b(\"?\s*[:=]\s*\"?)([^\"',\s}\]]+)"
    ),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{6,}"),
    # The vendor key formats seen in this deployment family: sk-…, sk-ant-…, sk-proj-…, key-…,
    # ghp_…, AIza…. The multi-segment alternative is what catches the Anthropic and OpenAI project
    # formats, whose second segment ("ant", "proj") is short enough that a single-segment rule
    # walks straight past the whole key.
    re.compile(r"\b(?:sk|key|ghp|github_pat|AIza)(?:[-_][A-Za-z0-9]{3,}){2,}\b"),
    re.compile(r"\b(?:sk|key|ghp|github_pat|AIza)[-_][A-Za-z0-9]{6,}"),
    # Long opaque runs are echoed identifiers, never prose worth returning to a caller.
    re.compile(r"\b[0-9a-fA-F]{24,}\b"),
    re.compile(r"\b[A-Za-z0-9+/]{32,}={0,2}\b"),
)


def scrub(text: str) -> str:
    """Replace every credential-shaped run with a marker that keeps the shape readable."""
    cleaned = text or ""
    for pattern in _PATTERNS:
        cleaned = pattern.sub(_mask, cleaned)
    return cleaned


def _mask(match: re.Match[str]) -> str:
    # Assignment shapes keep their key name so an operator can still tell which field tripped.
    groups = match.groups()
    if len(groups) >= 3 and groups[0] and groups[1]:
        return f"{groups[0]}{groups[1]}[redacted]"
    head = match.group(0).split()
    if len(head) > 1:
        return f"{head[0]} [redacted]"
    return "[redacted]"


def vendor_body(body: str | bytes | None, *, limit: int = _BODY_LIMIT) -> str:
    """A readable, safe excerpt of a vendor response body.

    A JSON error object contributes only its message and type; anything else contributes a
    single-line scrubbed excerpt, because a body that is not the documented error shape is exactly
    the case where an upstream proxy has echoed a request.
    """
    if body is None:
        return ""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    text = " ".join(body.split())
    if not text:
        return ""
    try:
        parsed = json.loads(body)
    except (ValueError, TypeError):
        parsed = None
    if isinstance(parsed, dict):
        error = parsed.get("error")
        source = error if isinstance(error, dict) else parsed
        fields = []
        for name in ("type", "code"):
            value = source.get(name)
            if isinstance(value, (str, int)):
                fields.append(str(value))
        message = source.get("message")
        if isinstance(message, str) and message.strip():
            fields.append(scrub(" ".join(message.split())))
        if fields:
            return " ".join(fields)[:limit]
    return scrub(text)[:limit]


def public_error_text(value: object, *, limit: int = 1000) -> str:
    """The last pass before an exception string reaches a caller-visible column or stream frame."""
    text = str(value or "")
    if not text:
        return ""
    return scrub(" ".join(text.split()))[:limit]
