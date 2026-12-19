import socket
from unittest.mock import patch

import httpx

from app.config import settings
from app.webhooks import (
    deliver_webhook,
    resolve_webhook_target,
    validate_webhook_url,
)

PUBLIC_ADDRESS = "93.184.216.34"
PUBLIC_V6 = "2606:2800:220:1:248:1893:25c8:1946"
_REAL_CLIENT = httpx.Client


def _resolver(address: str, calls: list[str] | None = None, extra: tuple[str, ...] = ()):
    """Stand in for the resolver so the suite never reaches DNS, and count the lookups."""

    def fake(hostname, port, **_kwargs):
        if calls is not None:
            calls.append(hostname)
        answers = [address, *extra]
        return [
            (socket.AF_INET6 if ":" in answer else socket.AF_INET, socket.SOCK_STREAM, 6, "", (answer, port))
            for answer in answers
        ]

    return fake


def _client(status: int = 200, seen: list[httpx.Request] | None = None):
    built: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, request=request)

    transport = httpx.MockTransport(handler)

    def factory(**kwargs):
        built.append(1)
        return _REAL_CLIENT(transport=transport, **kwargs)

    factory.built = built
    return factory


def _patched_client(factory):
    return patch("app.webhooks.httpx.Client", side_effect=factory)


def test_webhook_signature_and_delivery():
    seen: list[httpx.Request] = []
    with _patched_client(_client(seen=seen)):
        delivered = deliver_webhook(
            "https://example.com/task",
            {"task_id": "task-1", "status": "succeeded"},
            secret="secret",
        )

    assert delivered is True
    assert seen[0].headers["X-Hermes-Signature"].startswith("sha256=")


def test_webhook_rejects_private_targets():
    assert validate_webhook_url("https://example.com/callback") is True
    assert validate_webhook_url("http://127.0.0.1/callback") is False
    assert validate_webhook_url("http://10.0.0.1/callback") is False
    assert validate_webhook_url("ftp://example.com/callback") is False


def test_resolving_once_pins_the_authority_to_the_checked_address():
    calls: list[str] = []
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_ADDRESS, calls)):
        target = resolve_webhook_target("https://hooks.example.com:8443/callback?x=1#frag")

    assert calls == ["hooks.example.com"]
    assert target is not None
    assert target.url == f"https://{PUBLIC_ADDRESS}:8443/callback?x=1#frag"
    assert target.headers == {"Host": "hooks.example.com:8443"}
    assert target.sni_hostname == "hooks.example.com"


def test_plain_http_pin_keeps_host_without_an_sni_override():
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_ADDRESS)):
        target = resolve_webhook_target("http://hooks.example.com/callback")

    assert target is not None
    assert target.url == f"http://{PUBLIC_ADDRESS}:80/callback"
    assert target.headers == {"Host": "hooks.example.com"}
    assert target.sni_hostname is None


def test_ipv6_pin_brackets_the_dial_address():
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_V6)):
        target = resolve_webhook_target("https://hooks.example.com/callback")

    assert target is not None
    assert target.url == f"https://[{PUBLIC_V6}]:443/callback"
    assert target.headers == {"Host": "hooks.example.com"}


def test_private_resolution_is_refused_even_when_the_url_looks_public():
    with patch("app.webhooks.socket.getaddrinfo", _resolver("10.0.0.5")):
        assert resolve_webhook_target("https://evil.example.com/callback") is None
        assert validate_webhook_url("https://evil.example.com/callback", resolve=True) is False
    assert validate_webhook_url("https://evil.example.com/callback") is True


def test_a_single_private_answer_in_a_split_horizon_is_refused():
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_ADDRESS, extra=("169.254.169.254",))):
        assert resolve_webhook_target("https://evil.example.com/callback") is None


def test_literal_addresses_are_checked_but_never_rewritten_or_resolved():
    calls: list[str] = []
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_ADDRESS, calls)):
        literal = resolve_webhook_target("https://93.184.216.34/callback")
        assert literal is not None
        assert literal.url == "https://93.184.216.34/callback"
        assert literal.headers == {}
        assert literal.sni_hostname is None
        assert resolve_webhook_target("http://127.0.0.1/callback") is None
    assert calls == []


def test_private_network_flag_skips_resolution_and_pinning(monkeypatch):
    monkeypatch.setattr(settings, "webhook_allow_private_networks", True)
    calls: list[str] = []
    with patch("app.webhooks.socket.getaddrinfo", _resolver("127.0.0.1", calls)):
        target = resolve_webhook_target("http://internal.example.com/callback")

    assert target is not None
    assert target.url == "http://internal.example.com/callback"
    assert target.headers == {}
    assert calls == []


def test_delivery_dials_the_address_the_checker_saw_without_a_second_lookup(monkeypatch):
    monkeypatch.setattr(settings, "webhook_allow_private_networks", False)
    calls: list[str] = []
    seen: list[httpx.Request] = []
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_ADDRESS, calls)), _patched_client(
        _client(seen=seen)
    ):
        delivered = deliver_webhook(
            "https://hooks.example.com/callback",
            {"task_id": "task-1", "status": "succeeded"},
            secret="secret",
            attempts=1,
            resolve=True,
        )

    assert delivered is True
    assert calls == ["hooks.example.com"]
    request = seen[0]
    assert request.url.host == PUBLIC_ADDRESS
    assert request.headers["Host"] == "hooks.example.com"
    assert request.extensions["sni_hostname"] == "hooks.example.com"
    assert request.headers["X-Hermes-Signature"].startswith("sha256=")


def test_refused_target_never_opens_a_client(monkeypatch):
    monkeypatch.setattr(settings, "webhook_allow_private_networks", False)
    factory = _client()
    with patch("app.webhooks.socket.getaddrinfo", _resolver("127.0.0.1")):
        delivered = deliver_webhook(
            "http://rebind.example.com/callback",
            {"task_id": "task-1"},
            attempts=1,
            resolve=True,
        )

    assert delivered is False
    assert factory.built == []


def test_pinned_delivery_does_not_follow_a_redirect(monkeypatch):
    monkeypatch.setattr(settings, "webhook_allow_private_networks", False)
    seen: list[httpx.Request] = []
    with patch("app.webhooks.socket.getaddrinfo", _resolver(PUBLIC_ADDRESS)), _patched_client(
        _client(status=302, seen=seen)
    ):
        delivered = deliver_webhook(
            "https://hooks.example.com/callback",
            {"task_id": "task-1"},
            attempts=1,
            resolve=True,
        )

    assert delivered is False
    assert len(seen) == 1


def test_localhost_names_are_rejected_by_both_layers():
    assert validate_webhook_url("http://localhost:8000/callback") is False
    assert validate_webhook_url("http://metadata.localhost/callback", resolve=True) is False
