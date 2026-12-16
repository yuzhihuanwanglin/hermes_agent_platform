from hashlib import sha256
import hmac
import json
from time import sleep
from typing import Any
from urllib.parse import urlparse

import httpx


def validate_webhook_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    hostname = parsed.hostname.lower()
    if hostname in ("localhost", "127.0.0.1", "::1") or hostname.endswith(".localhost"):
        return False
    if hostname.startswith(("10.", "127.", "169.254.", "192.168.")):
        return False
    if hostname.startswith("172.") and len(hostname.split(".")) > 1:
        try:
            if 16 <= int(hostname.split(".")[1]) <= 31:
                return False
        except ValueError:
            pass
    return True


def deliver_webhook(
    url: str,
    payload: dict[str, Any],
    secret: str | None = None,
    attempts: int = 3,
) -> bool:
    if not validate_webhook_url(url):
        return False
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if secret:
        signature = hmac.new(secret.encode("utf-8"), body, sha256).hexdigest()
        headers["X-Hermes-Signature"] = f"sha256={signature}"
    for attempt in range(attempts):
        try:
            response = httpx.post(url, content=body, headers=headers, timeout=10)
            if response.status_code < 300:
                return True
        except httpx.RequestError:
            pass
        if attempt + 1 < attempts:
            sleep(2 ** attempt)
    return False
