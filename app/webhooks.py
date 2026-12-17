from hashlib import sha256
import hmac
import ipaddress
import json
import socket
from time import sleep
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import settings


def _is_denied_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )


def validate_webhook_url(url: str, resolve: bool = False) -> bool:
    """Reject non-HTTP(S) targets and internal addresses.

    With ``resolve`` the hostname is looked up and every returned address must be public;
    that variant runs in the worker, while the API accepts on the cheap checks so that no
    unit test has to reach a resolver.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    if settings.webhook_allow_private_networks:
        return True
    hostname = parsed.hostname.lower().strip("[]").rstrip(".")
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return False
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return not _is_denied_address(literal)
    if not resolve:
        return True
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError):
        return False
    addresses = []
    for info in infos:
        try:
            addresses.append(ipaddress.ip_address(info[4][0]))
        except ValueError:
            return False
    if not addresses:
        return False
    return not any(_is_denied_address(address) for address in addresses)


def deliver_webhook(
    url: str,
    payload: dict[str, Any],
    secret: str | None = None,
    attempts: int = 3,
    resolve: bool = False,
) -> bool:
    """``resolve`` re-checks the host against the resolver in the process that opens the socket."""
    if not validate_webhook_url(url, resolve=resolve):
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
