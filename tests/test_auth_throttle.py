"""The credential-failure throttle: what it counts, what it refuses, and what it must not do.

Three claims need their own evidence rather than a reading of the code:

* refusals are bucketed by client address, so one noisy client cannot lock out another, and the
  address is only taken from ``X-Forwarded-For`` when the deployment says it sits behind a proxy;
* the limit is on *rejected* credentials, so a correct key never spends budget;
* the guard answers before the key is compared, which is a deliberate consequence: an address that
  is already over its limit waits out the window even with the right key.

The window itself is exercised against an injected clock, so no case here sleeps to pass.
"""

import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.throttle import SlidingWindow, _credential_failures, client_address

client = TestClient(app)
ADMIN_URL = "/v1/admin/tenants"
TENANT_URL = "/v1/agents"
WRONG_ADMIN = "Bearer definitely-not-the-admin-key"
WRONG_TENANT = "Bearer tenant-key-that-is-not-a-row"
RIGHT_ADMIN = "Bearer change-me"


def headers_from(address: str, authorization: str) -> dict[str, str]:
    """One call as the API sees it: the address the entry proxy reported plus the key offered."""
    return {"Authorization": authorization, "X-Forwarded-For": address}


@pytest.fixture(autouse=True)
def isolated_buckets():
    """The counters live in the module, so a case must not inherit another case's refusals."""
    _credential_failures.reset()
    yield
    _credential_failures.reset()


def test_window_blocks_only_after_the_limit_and_frees_when_the_window_passes():
    clock = [1000.0]
    window = SlidingWindow(clock=lambda: clock[0])

    for _ in range(3):
        assert window.blocked_seconds("a", limit=3, window_seconds=60) == 0.0
        window.record("a", window_seconds=60)

    blocked = window.blocked_seconds("a", limit=3, window_seconds=60)
    assert blocked == pytest.approx(60.0), blocked

    # A blocked attempt must not extend its own sentence, or a client that keeps retrying is
    # punished forever instead of until the oldest stamp falls out of the window.
    for _ in range(5):
        window.blocked_seconds("a", limit=3, window_seconds=60)
    clock[0] = 1059.5
    assert window.blocked_seconds("a", limit=3, window_seconds=60) == pytest.approx(0.5)
    clock[0] = 1060.5
    assert window.blocked_seconds("a", limit=3, window_seconds=60) == 0.0


def test_window_gives_each_address_its_own_budget_and_drops_the_oldest_when_full():
    clock = [100.0]
    window = SlidingWindow(max_clients=2, clock=lambda: clock[0])
    window.record("first", window_seconds=60)
    window.record("second", window_seconds=60)

    # Buckets are per address: the second client still has its full budget.
    assert window.blocked_seconds("first", limit=1, window_seconds=60) > 0
    assert window.blocked_seconds("second", limit=1, window_seconds=60) > 0
    assert window.blocked_seconds("unseen", limit=1, window_seconds=60) == 0.0

    # Past the capacity, the least recently stamped bucket is gone, judged by the budget it has
    # left rather than by an accessor the module deliberately does not expose.
    clock[0] = 101.0
    window.record("third", window_seconds=60)
    assert window.blocked_seconds("first", limit=1, window_seconds=60) == 0.0
    assert window.blocked_seconds("third", limit=1, window_seconds=60) > 0


def test_address_follows_the_forwarded_header_only_when_trusted(monkeypatch):
    class FakeClient:
        host = "10.0.0.5"

    class FakeRequest:
        def __init__(self, headers):
            self.client = FakeClient()
            self.headers = headers

    monkeypatch.setattr(settings, "trust_forwarded_for", True)
    # The trusted hop is the one that appended its own view of the peer, so the bucket follows the
    # LAST element; the leading entry is whatever the client claimed and must not choose the bucket.
    assert client_address(FakeRequest({"x-forwarded-for": "203.0.113.7, 70.41.3.18"})) == "70.41.3.18"
    assert client_address(FakeRequest({"x-forwarded-for": "192.0.2.99, 203.0.113.9"})) == "203.0.113.9"
    assert client_address(FakeRequest({"x-forwarded-for": " 198.51.100.3 ,"})) == "198.51.100.3"
    assert client_address(FakeRequest({})) == "10.0.0.5"

    # Untrusted: a client may claim any address in the header, so the claim is discarded entirely.
    monkeypatch.setattr(settings, "trust_forwarded_for", False)
    assert client_address(FakeRequest({"x-forwarded-for": "203.0.113.7"})) == "10.0.0.5"
    assert client_address(None) == "unknown"


def test_admin_side_answers_429_once_an_address_is_over_its_limit(monkeypatch):
    monkeypatch.setattr(settings, "auth_admin_fail_limit", 2)
    monkeypatch.setattr(settings, "auth_fail_window_seconds", 60)
    monkeypatch.setattr(settings, "trust_forwarded_for", True)

    for _ in range(2):
        refused = client.get(ADMIN_URL, headers=headers_from("203.0.113.9", WRONG_ADMIN))
        assert refused.status_code == 401, refused.text

    blocked = client.get(ADMIN_URL, headers=headers_from("203.0.113.9", WRONG_ADMIN))
    assert blocked.status_code == 429, blocked.text
    assert blocked.headers.get("retry-after"), dict(blocked.headers)
    assert 0 < int(blocked.headers["retry-after"]) <= 60, blocked.headers["retry-after"]
    assert "AUTH_ADMIN_FAIL_LIMIT" in blocked.json()["detail"], blocked.text

    # The refusal happens before the key is compared, so the right key cannot jump the queue.
    same_address = client.get(ADMIN_URL, headers=headers_from("203.0.113.9", RIGHT_ADMIN))
    assert same_address.status_code == 429, same_address.text
    # Another address keeps its own budget, and a clean address still gets 401 for a bad key.
    other = client.get(ADMIN_URL, headers=headers_from("198.51.100.4", WRONG_ADMIN))
    assert other.status_code == 401, other.text


def test_a_correct_key_never_spends_the_budget(monkeypatch):
    monkeypatch.setattr(settings, "auth_admin_fail_limit", 2)
    monkeypatch.setattr(settings, "auth_fail_window_seconds", 60)
    monkeypatch.setattr(settings, "trust_forwarded_for", True)

    for _ in range(5):
        ok = client.get(ADMIN_URL, headers=headers_from("198.51.100.7", RIGHT_ADMIN))
        assert ok.status_code == 200, ok.text

    refused = client.get(ADMIN_URL, headers=headers_from("198.51.100.7", WRONG_ADMIN))
    assert refused.status_code == 401, refused.text


def test_tenant_side_buckets_separately_from_the_admin_side(monkeypatch):
    monkeypatch.setattr(settings, "auth_tenant_fail_limit", 1)
    monkeypatch.setattr(settings, "auth_admin_fail_limit", 5)
    monkeypatch.setattr(settings, "auth_fail_window_seconds", 60)
    monkeypatch.setattr(settings, "trust_forwarded_for", True)

    first = client.get(TENANT_URL, headers=headers_from("203.0.113.9", WRONG_TENANT))
    assert first.status_code == 401, first.text
    second = client.get(TENANT_URL, headers=headers_from("203.0.113.9", WRONG_TENANT))
    assert second.status_code == 429, second.text
    assert "AUTH_TENANT_FAIL_LIMIT" in second.json()["detail"], second.text

    # The two surfaces keep separate counters, so hammering tenant routes cannot lock the console.
    admin = client.get(ADMIN_URL, headers=headers_from("203.0.113.9", WRONG_ADMIN))
    assert admin.status_code == 401, admin.text


def test_zero_limit_stands_the_side_down_without_raising(monkeypatch):
    monkeypatch.setattr(settings, "auth_admin_fail_limit", 0)
    for _ in range(5):
        assert client.get(ADMIN_URL, headers={"Authorization": WRONG_ADMIN}).status_code == 401
    assert client.get(ADMIN_URL, headers={"Authorization": RIGHT_ADMIN}).status_code == 200


def test_guard_raises_the_http_refusal_directly(monkeypatch):
    from app.throttle import reject_credential_attempts

    monkeypatch.setattr(settings, "auth_admin_fail_limit", 0)
    monkeypatch.setattr(settings, "auth_fail_window_seconds", 60)
    assert reject_credential_attempts("admin", None) is None

    monkeypatch.setattr(settings, "auth_admin_fail_limit", 1)
    _credential_failures.record("admin:unknown", window_seconds=60)
    started = time.monotonic()
    with pytest.raises(HTTPException) as raised:
        reject_credential_attempts("admin", None)
    assert raised.value.status_code == 429
    assert int(raised.value.headers["Retry-After"]) >= 1, raised.value.headers
    assert time.monotonic() - started < 1, "the guard must answer from the bucket, not by sleeping"


def test_the_block_names_its_reason_and_budget_in_headers_on_the_tenant_side(monkeypatch, caplog):
    """Prose is not a contract: a blocked tenant caller must be able to read the budget off headers.

    The two refusal shapes are kept apart deliberately. A 401 comes from the key check and carries
    no rate-limit headers at all; a 429 comes from the guard and must name the rule, the limit, and
    that nothing is left. The administrator key is then offered on a tenant route from the blocked
    address: it would otherwise answer 403, so a 429 there is the evidence that the guard speaks
    before any key is looked at.
    """
    import logging

    monkeypatch.setattr(settings, "auth_tenant_fail_limit", 2)
    monkeypatch.setattr(settings, "auth_admin_fail_limit", 5)
    monkeypatch.setattr(settings, "auth_fail_window_seconds", 60)
    monkeypatch.setattr(settings, "trust_forwarded_for", True)
    address = "203.0.113.41"

    for _ in range(2):
        refused = client.get(TENANT_URL, headers=headers_from(address, WRONG_TENANT))
        assert refused.status_code == 401, refused.text
        assert "x-hermes-reason" not in {k.lower() for k in refused.headers}, dict(refused.headers)
        assert "x-ratelimit-limit" not in {k.lower() for k in refused.headers}, dict(refused.headers)

    caplog.set_level(logging.INFO, logger="hermes.audit")
    blocked = client.get(TENANT_URL, headers=headers_from(address, WRONG_TENANT))
    assert blocked.status_code == 429, blocked.text
    assert blocked.headers["X-Hermes-Reason"] == "credential_rejections_exceeded", dict(blocked.headers)
    assert blocked.headers["X-RateLimit-Limit"] == "2", blocked.headers["X-RateLimit-Limit"]
    assert blocked.headers["X-RateLimit-Remaining"] == "0", blocked.headers["X-RateLimit-Remaining"]
    reset = int(blocked.headers["X-RateLimit-Reset"])
    assert 0 < reset <= 60, blocked.headers["X-RateLimit-Reset"]
    assert int(blocked.headers["Retry-After"]) == reset, dict(blocked.headers)
    events = [getattr(record, "audit_event", "") for record in caplog.records]
    assert events.count("auth_throttled") == 1, events
    assert [getattr(record, "surface", "") for record in caplog.records if getattr(record, "audit_event", "") == "auth_throttled"] == ["tenant"]

    # Blocked means blocked: a key that would get a different answer is still turned away here.
    admin_key_on_tenant_route = client.get(TENANT_URL, headers=headers_from(address, RIGHT_ADMIN))
    assert admin_key_on_tenant_route.status_code == 429, admin_key_on_tenant_route.text
    # The budget is per address, so a clean client is untouched by this one's sentence.
    clean = client.get(TENANT_URL, headers=headers_from("198.51.100.41", WRONG_TENANT))
    assert clean.status_code == 401, clean.text
