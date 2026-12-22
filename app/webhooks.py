from hashlib import sha256
import hmac
import ipaddress
import json
import socket
from time import sleep
from typing import Any, NamedTuple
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


class WebhookTarget(NamedTuple):
    """Where to dial, plus what the destination expects to see on the wire."""

    url: str
    headers: dict[str, str]
    sni_hostname: str | None


def _parse_denied_host(url: str) -> tuple[str, int, str] | None:
    """Cheap checks shared by both layers; returns (host, port, authority) when the URL form is allowed."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    hostname = parsed.hostname.lower().strip("[]").rstrip(".")
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    authority = hostname if parsed.port is None else f"{hostname}:{parsed.port}"
    return hostname, port, authority


def _literal_address(hostname: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(hostname)
    except ValueError:
        return None


def resolve_webhook_target(url: str) -> WebhookTarget | None:
    """The webhook leg's view of :func:`pin_public_address`, gated by its own escape switch."""
    target, _ = pin_public_address(url, allow_private=settings.webhook_allow_private_networks)
    return target


def pin_public_address(url: str, *, allow_private: bool = False) -> tuple[WebhookTarget | None, str]:
    """Resolve once, screen the answer, and return a target that dials that same address.

    Returning the address rather than a boolean is what closes the rebinding window: the caller
    never resolves twice, so a name that answers publicly to the checker and privately to the
    connector cannot get through. The original hostname survives as ``Host`` plus the
    ``sni_hostname`` extension, which is also what the certificate is verified against.

    The second element names the screen that spoke, so a site that must report a refusal to an
    operator quotes it instead of guessing. ``allow_private`` stays per call site: the webhook leg
    and the vendor leg have separate keys and must not inherit each other's.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None, f"scheme '{parsed.scheme or 'none'}' is not http or https"
    if not parsed.hostname:
        return None, "the URL has no host to dial"
    host = _parse_denied_host(url)
    if host is None:
        return None, f"host '{parsed.hostname}' names this machine"
    hostname, port, authority = host
    if allow_private:
        return WebhookTarget(url, {}, None), ""
    literal = _literal_address(hostname)
    if literal is not None:
        if _is_denied_address(literal):
            return None, f"{literal} is a private, loopback, link-local or reserved address"
        return WebhookTarget(url, {}, None), ""
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        return None, f"'{hostname}' did not resolve ({exc.__class__.__name__})"
    addresses = []
    for info in infos:
        try:
            addresses.append(ipaddress.ip_address(info[4][0]))
        except ValueError:
            return None, f"'{hostname}' resolved to an address this check cannot read"
    if not addresses:
        return None, f"'{hostname}' resolved to no address"
    denied = [address for address in addresses if _is_denied_address(address)]
    if denied:
        listed = ", ".join(str(address) for address in denied[:3])
        return None, f"'{hostname}' resolves to {listed}, which is inside this network"
    address = addresses[0]
    netloc = f"[{address}]:{port}" if address.version == 6 else f"{address}:{port}"
    scheme = parsed.scheme
    path = parsed.path or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    fragment = f"#{parsed.fragment}" if parsed.fragment else ""
    return (
        WebhookTarget(
            f"{scheme}://{netloc}{path}{query}{fragment}",
            {"Host": authority},
            hostname if scheme == "https" else None,
        ),
        "",
    )


def validate_webhook_url(url: str, resolve: bool = False) -> bool:
    """Reject non-HTTP(S) targets and internal addresses.

    Address literals are screened in both layers. Hostnames are only looked up when
    ``resolve`` is set: that variant runs in the worker and pins the connection to the
    address it checked, while the API accepts on the cheap checks so that no unit test has
    to reach a resolver.
    """
    host = _parse_denied_host(url)
    if host is None:
        return False
    if settings.webhook_allow_private_networks:
        return True
    literal = _literal_address(host[0])
    if literal is not None:
        return not _is_denied_address(literal)
    return resolve_webhook_target(url) is not None if resolve else True


def url_is_publicly_routable(url: str) -> bool:
    """The resolver-free half of the webhook screen, exported for the other outbound dial sites.

    A model provider endpoint is screened the same way a webhook is: the platform must not be
    talked into dialling its own network or a cloud metadata address. This variant only rejects
    what is provably internal from the text alone -- an address literal in a private range, or a
    ``localhost`` name -- because the caller that stores the URL has no business running a
    resolver. ``resolve_webhook_target`` remains the dial-time check that pins the answer.
    """
    host = _parse_denied_host(url)
    if host is None:
        return False
    literal = _literal_address(host[0])
    return literal is None or not _is_denied_address(literal)


def deliver_webhook(
    url: str,
    payload: dict[str, Any],
    secret: str | None = None,
    attempts: int = 3,
    resolve: bool = False,
) -> bool:
    """``resolve`` dials the address the checker saw instead of resolving the name a second time."""
    target = resolve_webhook_target(url) if resolve else None
    if resolve and target is None:
        return False
    if target is None:
        if not validate_webhook_url(url):
            return False
        target = WebhookTarget(url, {}, None)
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", **target.headers}
    if secret:
        signature = hmac.new(secret.encode("utf-8"), body, sha256).hexdigest()
        headers["X-Hermes-Signature"] = f"sha256={signature}"
    for attempt in range(attempts):
        try:
            with httpx.Client(timeout=10, follow_redirects=False) as client:
                request = client.build_request("POST", target.url, content=body, headers=headers)
                if target.sni_hostname:
                    request.extensions["sni_hostname"] = target.sni_hostname
                response = client.send(request)
            if response.status_code < 300:
                return True
        except httpx.RequestError:
            pass
        if attempt + 1 < attempts:
            sleep(2 ** attempt)
    return False
