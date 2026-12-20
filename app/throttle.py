"""Per-client throttle on rejected credentials.

Nothing else in the codebase counts failed authentications, so a leaked key list could be tried
one after another for as long as the process lives. This module caps that: each rejected
credential adds a stamp to the client address that offered it, and a window holding the limit
answers 429 before any key comparison happens.

Two facts bound what this protects. The client address is whatever the socket or the entry proxy
reports -- see ``settings.trust_forwarded_for`` -- and the ceiling is per deployment only when
``AUTH_FAIL_STORE_URL`` names a shared store; otherwise each worker counts its own rejections. Both
are stated here because the audit lines carry a fingerprint of that address and a reader needs to
know what it identifies.
"""

import hashlib
import math
import threading
import time
from collections import OrderedDict

import redis
from fastapi import HTTPException, Request

from app.config import settings
from app.observability import audit

# Memory guard only: a spray of distinct addresses may not grow the table without bound. The
# oldest-idle entry is dropped first, which costs an attacker its own bucket history.
_MAX_TRACKED_CLIENTS = 4096


class SlidingWindow:
    def __init__(self, *, max_clients: int = _MAX_TRACKED_CLIENTS, clock=time.monotonic):
        self._stamps: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()
        self._clock = clock
        self._max_clients = max_clients

    def blocked_seconds(self, client: str, *, limit: int, window_seconds: int) -> float:
        """Seconds until a slot frees for ``client``, or 0 when the window still has one.

        A rejection is not stamped here, so blocked traffic cannot slide its own window forward
        forever; only ``record`` moves the counter.
        """
        now = self._clock()
        cutoff = now - window_seconds
        with self._lock:
            stamps = self._stamps.get(client)
            if not stamps:
                return 0.0
            kept = [stamp for stamp in stamps if stamp > cutoff]
            if len(kept) < limit:
                if kept:
                    self._stamps[client] = kept
                return 0.0
            self._stamps[client] = kept
            self._stamps.move_to_end(client)
            return max(0.0, kept[0] + window_seconds - now)

    def record(self, client: str, *, window_seconds: int) -> None:
        now = self._clock()
        cutoff = now - window_seconds
        with self._lock:
            stamps = self._stamps.get(client, [])
            kept = [stamp for stamp in stamps if stamp > cutoff]
            kept.append(now)
            self._stamps[client] = kept
            self._stamps.move_to_end(client)
            while len(self._stamps) > self._max_clients:
                self._stamps.popitem(last=False)

    def reset(self) -> None:
        with self._lock:
            self._stamps.clear()


_credential_failures = SlidingWindow()
_credential_failures = SlidingWindow()

# One sorted set per bucket; the member is the stamp itself, so a window is a count of distinct
# rejections rather than a single key whose expiry cannot express "the last N seconds".
_SHARED_PREFIX = "hermes:auth-fail:"
# A store that is down must not add its connect timeout to every authentication, and must not be
# silently trusted: the failure is audited once per back-off period.
_SHARED_PROBE_SECONDS = 5.0


class SharedSlidingWindow:
    """The same window as ``SlidingWindow``, held in Redis so a worker pool shares one budget.

    Wall-clock scores are used instead of ``time.monotonic`` because the stamps have to mean the
    same instant in every process. The window is trimmed on both reads and writes, so an idle
    address costs nothing to evaluate and a busy one is bounded by ``window_seconds`` of stamps.
    """

    def __init__(self, url: str, *, timeout: float = 1.0):
        self._client = redis.Redis.from_url(
            url,
            socket_timeout=timeout,
            socket_connect_timeout=timeout,
            decode_responses=True,
        )

    def _pipeline(self, client: str, cutoff: float):
        pipe = self._client.pipeline(transaction=False)
        key = f"{_SHARED_PREFIX}{client}"
        pipe.zremrangebyscore(key, 0, cutoff)
        return key, pipe

    def record(self, client: str, *, window_seconds: int) -> None:
        now = time.time()
        key, pipe = self._pipeline(client, now - window_seconds)
        pipe.zadd(key, {f"{now:.6f}": now})
        pipe.expire(key, window_seconds)
        pipe.execute()

    def blocked_seconds(self, client: str, *, limit: int, window_seconds: int) -> float:
        now = time.time()
        key, pipe = self._pipeline(client, now - window_seconds)
        pipe.zcard(key)
        pipe.zrange(key, 0, limit, withscores=True)
        # The pipeline answers in the order the commands were queued: trim, count, oldest stamps.
        _trimmed, size, oldest = pipe.execute()
        if size < limit or not oldest:
            return 0.0
        # ``oldest`` holds the ``limit`` earliest stamps still in the window; the one that frees a
        # slot first is the earliest of them.
        return max(0.0, oldest[0][1] + window_seconds - now)


_shared_window: SharedSlidingWindow | None = None
_shared_window_url: str | None = None
_shared_down_until = 0.0
_shared_lock = threading.Lock()


def _shared_for_settings() -> SharedSlidingWindow | None:
    """The configured shared window, or None when this deployment counts per process.

    A store that cannot be reached is set aside for ``_SHARED_PROBE_SECONDS`` rather than retried on
    every authentication, and the set-aside is audited -- the ceiling degrades to one worker during
    it, which has to be visible in the ledger instead of reading as "no throttling needed".
    """
    global _shared_window, _shared_window_url, _shared_down_until
    url = (settings.auth_fail_store_url or "").strip()
    failure: tuple[str, BaseException] | None = None
    with _shared_lock:
        if not url:
            _shared_window = None
            _shared_window_url = None
            return None
        if _shared_window is not None and _shared_window_url == url:
            return _shared_window
        if _shared_down_until > time.monotonic():
            return None
        try:
            window: SharedSlidingWindow | None = SharedSlidingWindow(url)
        except Exception as exc:
            window = None
            failure = ("connect", exc)
        _shared_window = window
        _shared_window_url = url if window is not None else None
        if window is None:
            _shared_down_until = time.monotonic() + _SHARED_PROBE_SECONDS
    if failure is not None:
        audit("auth_throttle_store_unavailable", stage=failure[0], detail=str(failure[1])[:200])
    return _shared_window


def _note_shared_failure(exc: BaseException, stage: str) -> None:
    """Set the store aside after a read or write error, auditing the first one of each period."""
    global _shared_window, _shared_window_url, _shared_down_until
    now = time.monotonic()
    with _shared_lock:
        already_set_aside = _shared_down_until > now
        _shared_down_until = now + _SHARED_PROBE_SECONDS
        _shared_window = None
        _shared_window_url = None
    if not already_set_aside:
        audit("auth_throttle_store_unavailable", stage=stage, detail=str(exc)[:200])


def client_address(request: Request | None) -> str:
    """The address the throttle buckets by, or ``unknown`` when none can be established.

    With ``TRUST_FORWARDED_FOR`` on, the header is read from its **last** element, not its first:
    a proxy configured with nginx's ``$proxy_add_x_forwarded_for`` appends the peer it saw, so the
    leftmost entry is whatever the client claimed and would hand every attacker a fresh bucket.
    Taking the last entry trusts exactly one hop, which is the topology both deployment files describe.
    """
    if request is None:
        return "unknown"
    if settings.trust_forwarded_for:
        for candidate in reversed((request.headers.get("x-forwarded-for") or "").split(",")):
            if candidate.strip():
                return candidate.strip()
    client = request.client
    return client.host.strip() if client and client.host else "unknown"


def _fingerprint(address: str) -> str:
    return hashlib.sha256(address.encode("utf-8")).hexdigest()[:12]


def reject_credential_attempts(surface: str, request: Request | None) -> None:
    """Answer 429 when this address has already been rejected too often in the window.

    Call it before the key is compared, so a blocked client stops costing a hash lookup, and call
    ``count_credential_rejection`` on every path that refuses a credential.
    """
    limit = settings.auth_admin_fail_limit if surface == "admin" else settings.auth_tenant_fail_limit
    if limit <= 0:
        return
    address = client_address(request)
    client = f"{surface}:{address}"
    window_seconds = settings.auth_fail_window_seconds
    retry_after = _credential_failures.blocked_seconds(
        client, limit=limit, window_seconds=window_seconds
    )
    shared = _shared_for_settings()
    if shared is not None:
        try:
            # The larger of the two: a worker that has seen fewer rejections than the pool must not
            # reopen a block the shared window already holds.
            retry_after = max(retry_after, shared.blocked_seconds(client, limit=limit, window_seconds=window_seconds))
        except Exception as exc:
            _note_shared_failure(exc, "read")

    if retry_after <= 0:
        return
    seconds = max(1, math.ceil(retry_after))
    audit(
        "auth_throttled",
        surface=surface,
        client=_fingerprint(address),
        window_seconds=settings.auth_fail_window_seconds,
        limit=limit,
        retry_after_seconds=seconds,
    )
    raise HTTPException(
        status_code=429,
        detail=(
            f"Too many rejected {surface} API keys from this client address within "
            f"{settings.auth_fail_window_seconds}s. Retry in {seconds}s; the limit is set by "
            "AUTH_ADMIN_FAIL_LIMIT / AUTH_TENANT_FAIL_LIMIT and the window by "
            "AUTH_FAIL_WINDOW_SECONDS."
        ),
        headers={
            "Retry-After": str(seconds),
            # Machine-readable form of the same refusal: which rule spoke, what the budget was, and
            # that none of it is left. A client that only reads prose cannot back off correctly.
            "X-Hermes-Reason": "credential_rejections_exceeded",
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": str(seconds),
        },
    )


def count_credential_rejection(surface: str, request: Request | None) -> None:
    """Stamp one refused credential against the address that offered it."""
    limit = settings.auth_admin_fail_limit if surface == "admin" else settings.auth_tenant_fail_limit
    if limit <= 0:
        return
    client = f"{surface}:{client_address(request)}"
    window_seconds = settings.auth_fail_window_seconds
    _credential_failures.record(client, window_seconds=window_seconds)
    shared = _shared_for_settings()
    if shared is not None:
        try:
            shared.record(client, window_seconds=window_seconds)
        except Exception as exc:
            _note_shared_failure(exc, "write")
