"""M4 quota tests: the ceiling a row states, the reading a refusal quotes, and the window between.

Everything is measured through the HTTP surface, because the batch criterion is what a caller
observes at enqueue time: an over-quota call must return a 429 that names both the limit and the
current reading, an under-quota call must be untouched, and a ceiling of 0 must block every call
that removing the same row lets through. Each test owns its vendor, product, tenant and Agent, so
no reading here depends on another test's leftovers.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import QuotaPolicy, Task, UsageEvent, utcnow
from app.providers import ModelProviderError

client = TestClient(app)
ADMIN = {"Authorization": "Bearer change-me"}
PROBE_MODEL = "mkt4-probe-model"
# price_unit is 1_000_000, so the seeded prices make every hand-computed figure below plain:
# one minor currency unit per input token, two per output token.
INPUT_PRICE = 1_000_000
OUTPUT_PRICE = 2_000_000
ACCEPTED = 202


@pytest.fixture(autouse=True)
def credential_key(monkeypatch):
    monkeypatch.setattr(settings, "model_credential_encryption_key", Fernet.generate_key().decode("ascii"))


def _tenant(api_key: str, name: str) -> str:
    created = client.post(
        "/v1/admin/tenants",
        headers=ADMIN,
        json={"name": name, "api_key": api_key, "concurrency_limit": 10},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _vendor(vendor_id: str) -> str:
    created = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN,
        json={
            "id": vendor_id,
            "name": f"{vendor_id} 内部名",
            "base_url": "http://127.0.0.1:8099/v1",
            "models": [PROBE_MODEL],
            "api_token": "mkt4-vendor-token",
            "enabled": True,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _agent(api_key: str, vendor_id: str, name: str) -> str:
    created = client.post(
        "/v1/agents",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"name": name, "memory_mode": "none"},
    )
    assert created.status_code == 201, created.text
    agent_id = created.json()["id"]
    bound = client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"provider": vendor_id, "model": PROBE_MODEL},
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["provider"] == vendor_id
    return agent_id


def _product(vendor_id: str) -> str:
    created = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={
            "provider_id": vendor_id,
            "model_ref": PROBE_MODEL,
            "display_name": f"配额探针 {vendor_id}",
            "summary": "入队拦截用",
            "category": "probe-quota",
            "input_unit_price": INPUT_PRICE,
            "output_unit_price": OUTPUT_PRICE,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _publish(product_id: str, targets: list[dict]) -> None:
    response = client.put(
        f"/v1/admin/model-products/{product_id}/publications", headers=ADMIN, json={"targets": targets}
    )
    assert response.status_code == 200, response.text


def _apply(api_key: str, product_id: str) -> dict:
    response = client.post(
        "/v1/marketplace/subscriptions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"product_id": product_id, "requested_reason": "配额验证"},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def _decide(subscription_id: str, decision: str):
    return client.post(
        f"/v1/admin/marketplace/subscriptions/{subscription_id}/decision",
        headers=ADMIN,
        json={"decision": decision},
    )


def _approve(api_key: str, product_id: str) -> dict:
    row = _apply(api_key, product_id)
    decided = _decide(row["id"], "approve")
    assert decided.status_code == 200, decided.text
    return decided.json()


def _setup(slug: str, *, listed: bool = True, approved: bool = True) -> dict:
    """One private vendor, product, tenant and Agent, listed and subscribed on request."""
    api_key = f"mkt4-{slug}-tenant-key-1234"
    world = {
        "slug": slug,
        "api_key": api_key,
        "tenant_id": _tenant(api_key, f"MKT4 {slug}"),
        "vendor_id": _vendor(f"mkt4-{slug}"),
    }
    world["agent_id"] = _agent(api_key, world["vendor_id"], f"MKT4 {slug} agent")
    if listed:
        world["product_id"] = _product(world["vendor_id"])
        _publish(world["product_id"], [{"audience": "all_tenants"}])
        if approved:
            world["subscription"] = _approve(api_key, world["product_id"])
    return world


def _call(world: dict, *, in_tokens: int = 10, out_tokens: int = 5, idempotency: str | None = None):
    headers = {"Authorization": f"Bearer {world['api_key']}"}
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    answer = {
        "output": "noted",
        "model": PROBE_MODEL,
        "usage": {"prompt_tokens": in_tokens, "completion_tokens": out_tokens},
        "provider": world["vendor_id"],
    }
    # The vendor stays out of the batch: only the answer is faked, the task path and the ledger
    # write run for real, so the readings these tests quote are readings the code produced.
    with patch("app.providers.chat_completion", return_value=answer):
        return client.post(
            "/v1/tasks",
            headers=headers,
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "mode": "sync"},
        )


def _ok(world: dict, **kwargs):
    response = _call(world, **kwargs)
    assert response.status_code == ACCEPTED, _detail(response)
    assert response.json()["status"] == "succeeded", response.json()["error"]
    return response


def _put_quota(world: dict, period: str, **limits):
    return client.put(
        "/v1/admin/marketplace/quotas",
        headers=ADMIN,
        json={"tenant_id": world["tenant_id"], "product_id": world["product_id"], "period": period, **limits},
    )


def _get_quotas(**params) -> list[dict]:
    response = client.get("/v1/admin/marketplace/quotas", headers=ADMIN, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _delete_quota(world: dict, period: str, **overrides):
    params = {"tenant_id": world["tenant_id"], "product_id": world["product_id"], "period": period}
    params.update(overrides)
    return client.delete("/v1/admin/marketplace/quotas", headers=ADMIN, params=params)


def _events(world: dict) -> list[UsageEvent]:
    db = SessionLocal()
    try:
        return (
            db.query(UsageEvent)
            .filter(UsageEvent.tenant_id == world["tenant_id"])
            .order_by(UsageEvent.created_at.asc(), UsageEvent.id.asc())
            .all()
        )
    finally:
        db.close()


def _task_count(world: dict) -> int:
    db = SessionLocal()
    try:
        return db.query(Task).filter(Task.tenant_id == world["tenant_id"]).count()
    finally:
        db.close()


def _backdate(world: dict, *, in_tokens: int, out_tokens: int, cost: int | None) -> None:
    """Insert one ledger row dated yesterday, so the day and month windows can be told apart."""
    local_now = datetime.now().astimezone()
    yesterday = (local_now - timedelta(days=1)).replace(hour=0, minute=30, second=0, microsecond=0)
    if yesterday.month != local_now.month:
        pytest.skip("today is the first of the month, so no in-month-but-out-of-day window exists")
    db = SessionLocal()
    try:
        db.add(
            UsageEvent(
                tenant_id=world["tenant_id"],
                product_id=world["product_id"],
                provider_name=world["vendor_id"],
                model_ref=PROBE_MODEL,
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                total_tokens=in_tokens + out_tokens,
                vendor_reported_usage=True,
                cost_minor_units=cost,
                latency_ms=1,
                attempt_count=1,
                created_at=yesterday.astimezone(timezone.utc).replace(tzinfo=None),
            )
        )
        db.commit()
    finally:
        db.close()


def _prices(world: dict, *, clear: bool = False, **overrides) -> None:
    body: dict = {"clear_input_price": clear, "clear_output_price": clear}
    body.update(overrides)
    response = client.patch(f"/v1/admin/model-products/{world['product_id']}", headers=ADMIN, json=body)
    assert response.status_code == 200, response.text


def _detail(response) -> str:
    return str(response.json().get("detail", response.text))


def test_a_call_no_listing_covers_is_never_judged_and_books_no_product():
    world = _setup("unlisted", listed=False)

    _ok(world)

    rows = _events(world)
    assert len(rows) == 1
    assert rows[0].product_id is None and rows[0].cost_minor_units is None
    assert rows[0].provider_name == world["vendor_id"] and rows[0].model_ref == PROBE_MODEL


def test_withdrawing_the_listing_stops_judging_new_calls_but_keeps_the_ledger_row():
    world = _setup("shelf", approved=False)
    refused = _call(world)
    assert refused.status_code == 403, _detail(refused)

    _publish(world["product_id"], [])

    _ok(world)
    rows = _events(world)
    assert len(rows) == 1, "an unlisted call is not judged, but it is still booked"
    assert rows[0].product_id == world["product_id"], "the ledger must not lose the product it billed"


def test_a_listed_product_without_a_subscription_is_refused_before_anything_is_booked():
    world = _setup("nosub", approved=False)

    refused = _call(world)
    assert refused.status_code == 403, _detail(refused)
    detail = _detail(refused)
    assert "marketplace refusal" in detail
    assert world["product_id"] in detail and world["tenant_id"] in detail
    assert "no row in marketplace_subscriptions" in detail
    assert PROBE_MODEL in detail
    assert _task_count(world) == 0
    assert _events(world) == []


def test_pending_and_rejected_applications_refuse_and_only_approval_opens_the_call():
    world = _setup("states", approved=False)
    application = _apply(world["api_key"], world["product_id"])

    pending = _call(world)
    assert pending.status_code == 403, _detail(pending)
    assert "still pending an administrator decision" in _detail(pending)

    rejected = _decide(application["id"], "reject")
    assert rejected.status_code == 200, rejected.text
    refused = _call(world)
    assert refused.status_code == 403, _detail(refused)
    assert "was rejected by" in _detail(refused)
    assert _task_count(world) == 0

    assert _decide(application["id"], "approve").status_code >= 400, "a decided row is not re-decidable"
    reopened = _apply(world["api_key"], world["product_id"])
    assert reopened["status"] == "pending"
    assert _decide(reopened["id"], "approve").status_code == 200

    _ok(world)
    assert _task_count(world) == 1


def test_the_request_ceiling_refuses_with_the_limit_and_the_current_reading():
    world = _setup("requests")
    created = _put_quota(world, "day", max_requests=1)
    assert created.status_code == 201, _detail(created)

    _ok(world, in_tokens=3, out_tokens=4)

    second = _call(world, in_tokens=3, out_tokens=4)
    assert second.status_code == 429, _detail(second)
    detail = _detail(second)
    assert "quota exceeded" in detail and f"quota_policies row '{created.json()['id']}'" in detail
    assert "max_requests at 1 request(s)" in detail
    assert "already holds 1 request(s)" in detail
    assert world["product_id"] in detail and world["tenant_id"] in detail
    assert "day window" in detail and "UTC" in detail
    assert _task_count(world) == 1, "a refused call must not create a task row"
    assert len(_events(world)) == 1, "a refused call must not book a ledger row"


def test_a_ceiling_of_zero_blocks_every_call_and_removing_it_restores_them():
    world = _setup("zero")
    assert _put_quota(world, "day", max_requests=0).status_code == 201

    blocked = _call(world)
    assert blocked.status_code == 429, _detail(blocked)
    assert "max_requests at 0 request(s)" in _detail(blocked)
    assert _task_count(world) == 0

    removed = _delete_quota(world, "day")
    assert removed.status_code == 204, _detail(removed)
    assert _get_quotas(tenant_id=world["tenant_id"], product_id=world["product_id"]) == []

    _ok(world)
    assert _task_count(world) == 1


def _submit_in_flight(world: dict) -> str:
    """Submit a task and keep it queued, so the window holds a call the ledger has not seen."""
    with patch("app.routes.tasks.execute_task_by_id.apply_async"):
        response = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "mode": "async"},
        )
    assert response.status_code == ACCEPTED, _detail(response)
    return response.json()["id"]


def _rewrite_task(task_id: str, *, status: str | None = None, stamp: object = ...) -> None:
    db = SessionLocal()
    try:
        task = db.query(Task).filter(Task.id == task_id).one()
        if status is not None:
            task.status = status
        if stamp is not ...:
            snapshot = dict(task.config_snapshot)
            snapshot["marketplace_product_id"] = stamp
            task.config_snapshot = snapshot
        db.commit()
    finally:
        db.close()


def test_a_call_still_running_counts_against_the_request_ceiling():
    world = _setup("inflight")
    assert _put_quota(world, "day", max_requests=1).status_code == 201

    task_id = _submit_in_flight(world)

    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    detail = _detail(refused)
    assert "already holds 1 request(s)" in detail
    assert "0 booked in usage_events + 1 task(s) still queued or running" in detail
    assert _task_count(world) == 1, "a refused call must not add a second task row"
    assert _events(world) == [], "a call that has not finished has nothing metered yet"

    # the same call passes once that task is no longer in flight, so the reading above came from
    # the in-flight term rather than from a rule that always refuses
    _rewrite_task(task_id, status="succeeded")
    assert _call(world).status_code == ACCEPTED


def test_only_the_product_the_gate_judged_makes_an_in_flight_call_count():
    world = _setup("stamp")
    task_id = _submit_in_flight(world)

    # one in-flight call fills a ceiling of 1
    assert _put_quota(world, "day", max_requests=1).status_code == 201
    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    assert "0 booked in usage_events + 1 task(s) still queued or running" in _detail(refused)

    # the same task no longer counts once its admission stamp is gone, so a ceiling of 1 is open
    _rewrite_task(task_id, stamp=None)
    assert _call(world).status_code == ACCEPTED, "a task without an admission stamp meters nothing"

    # and a stamp naming another product must not fill this ceiling either: two booked rows plus
    # one in-flight row from a foreign product reads as two, under a ceiling of 2 that still passes
    _rewrite_task(task_id, stamp="some-other-product")
    assert _put_quota(world, "day", max_requests=2).status_code == 200
    assert _call(world).status_code == ACCEPTED, "another product's call must not fill this ceiling"

    # the same rows refuse once the stamp names this product again: two booked plus one in flight
    _rewrite_task(task_id, stamp=world["product_id"])
    assert _put_quota(world, "day", max_requests=3).status_code == 200
    tied = _call(world)
    assert tied.status_code == 429, _detail(tied)
    assert "2 booked in usage_events + 1 task(s) still queued or running" in _detail(tied)


def test_a_streamed_answer_books_one_ledger_row_and_no_task_row():
    world = _setup("streambook")

    async def answer(**_kwargs):
        yield "first half "
        yield "second half"

    with patch("app.providers.chat_completion_stream", answer):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
        )
    assert response.status_code == 200, _detail(response)
    assert "[DONE]" in response.text

    events = _events(world)
    assert len(events) == 1, "a streamed answer must reach the ledger exactly once"
    row = events[0]
    assert row.task_id is None, "a streamed answer has no task row to point at"
    assert row.product_id == world["product_id"]
    assert row.provider_name == world["vendor_id"]
    assert row.attempt_count == 1
    assert row.vendor_reported_usage is False
    assert (row.input_tokens, row.output_tokens, row.total_tokens) == (0, 0, 0)
    assert row.cost_minor_units is None, "an unreported token figure must not book a cost of zero"
    assert _task_count(world) == 0

    # and the row the stream booked is a row the request ceiling sees
    assert _put_quota(world, "day", max_requests=1).status_code == 201
    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    assert "already holds 1 request(s)" in _detail(refused)


def test_a_stream_that_never_completes_books_nothing():
    world = _setup("streamfail")

    async def truncated(**_kwargs):
        yield "half an answer"
        raise ModelProviderError("Model provider stream closed before the [DONE] sentinel")

    with patch("app.providers.chat_completion_stream", truncated):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
        )
    assert response.status_code == 200, _detail(response)
    assert "event: error" in response.text
    assert _events(world) == []
    assert _task_count(world) == 0


def test_no_quota_row_at_all_leaves_the_approved_call_open():
    world = _setup("norows")
    assert _get_quotas(tenant_id=world["tenant_id"], product_id=world["product_id"]) == []

    _ok(world)
    assert _task_count(world) == 1


def test_the_day_window_ignores_yesterday_and_the_month_window_counts_it():
    world = _setup("windows")
    _ok(world, in_tokens=10, out_tokens=5)  # 15 tokens today
    _backdate(world, in_tokens=500, out_tokens=499, cost=1498)  # 999 tokens yesterday

    assert _put_quota(world, "day", max_total_tokens=16).status_code == 201
    _ok(world, in_tokens=1, out_tokens=1)  # 17 today, 1016 in the month: only today counts

    at_limit = _put_quota(world, "day", max_total_tokens=17)
    assert at_limit.status_code == 200, _detail(at_limit)
    refused = _call(world, in_tokens=1, out_tokens=1)
    assert refused.status_code == 429, _detail(refused)
    detail = _detail(refused)
    assert "max_total_tokens at 17 token(s)" in detail
    assert "already holds 17 token(s)" in detail, "yesterday must not be counted in a day window"

    assert _delete_quota(world, "day").status_code == 204
    assert _put_quota(world, "month", max_total_tokens=1016).status_code == 201
    monthly = _call(world, in_tokens=1, out_tokens=1)
    assert monthly.status_code == 429, _detail(monthly)
    detail = _detail(monthly)
    assert "month window" in detail and "already holds 1016 token(s)" in detail


def test_the_cost_ceiling_counts_booked_cost_and_names_uncosted_rows():
    world = _setup("cost")
    _ok(world, in_tokens=10, out_tokens=5)  # 10 + 2*5 = 20 minor units
    _prices(world, clear=True)
    _ok(world, in_tokens=7, out_tokens=7)  # unpriced from here: the figure is unknown

    assert [row.cost_minor_units for row in _events(world)] == [20, None], (
        "a later price change must not rewrite an older row"
    )

    assert _put_quota(world, "day", max_cost_minor_units=20).status_code == 201
    refused = _call(world, in_tokens=1, out_tokens=1)
    assert refused.status_code == 429, _detail(refused)
    detail = _detail(refused)
    assert "max_cost_minor_units at 20 minor currency unit(s)" in detail
    assert "already holds 20 minor currency unit(s)" in detail
    assert "the reading ignores 1 ledger row(s) booked without a cost figure" in detail


def test_an_unpriced_product_never_trips_a_cost_ceiling_while_the_request_cap_still_bites():
    world = _setup("noprice")
    _prices(world, clear=True)

    assert _put_quota(world, "day", max_cost_minor_units=1).status_code == 201
    _ok(world, in_tokens=100, out_tokens=100)
    assert _events(world)[0].cost_minor_units is None

    capped = _put_quota(world, "day", max_cost_minor_units=1, max_requests=1)
    assert capped.status_code == 200, _detail(capped)
    assert capped.json()["max_requests"] == 1 and capped.json()["max_total_tokens"] is None
    refused = _call(world, in_tokens=1, out_tokens=1)
    assert refused.status_code == 429, _detail(refused)
    assert "max_requests at 1 request(s)" in _detail(refused)


def test_each_row_caps_its_own_period_and_one_row_per_triple_is_kept():
    world = _setup("periods")
    created = _put_quota(world, "day", max_requests=2)
    assert created.status_code == 201, _detail(created)
    assert _put_quota(world, "month", max_requests=3).status_code == 201

    rows = _get_quotas(tenant_id=world["tenant_id"], product_id=world["product_id"])
    assert sorted(row["period"] for row in rows) == ["day", "month"]
    assert all(row["max_total_tokens"] is None for row in rows)
    assert {row["display_name"] for row in rows} == {f"配额探针 {world['vendor_id']}"}
    assert rows[0]["model_name"] == PROBE_MODEL and rows[0]["currency"] == "USD"

    edited = _put_quota(world, "day", max_requests=5)
    assert edited.status_code == 200, _detail(edited)
    assert edited.json()["id"] == created.json()["id"]
    assert len(_get_quotas(tenant_id=world["tenant_id"], product_id=world["product_id"])) == 2
    assert len(_get_quotas(product_id=world["product_id"])) == 2
    assert _get_quotas(tenant_id=world["tenant_id"])[0]["product_id"] == world["product_id"]


def test_the_ledger_freezes_the_price_that_was_live_at_booking_time():
    world = _setup("frozen")
    _ok(world, in_tokens=10, out_tokens=5)
    _prices(world, input_unit_price=2 * INPUT_PRICE, output_unit_price=2 * OUTPUT_PRICE)
    _ok(world, in_tokens=10, out_tokens=5)

    assert [row.cost_minor_units for row in _events(world)] == [20, 40]
    assert _put_quota(world, "day", max_cost_minor_units=60).status_code == 201
    assert "already holds 60 minor currency unit(s)" in _detail(_call(world, in_tokens=1, out_tokens=1))


def test_an_idempotent_replay_returns_the_claimed_task_even_once_the_ceiling_has_dropped():
    world = _setup("replay")
    first = _ok(world, idempotency="mkt4-replay-key")
    claimed = first.json()["id"]

    assert _put_quota(world, "day", max_requests=0).status_code == 201
    replay = _call(world, idempotency="mkt4-replay-key")
    assert replay.status_code in (200, ACCEPTED), _detail(replay)
    assert replay.json()["id"] == claimed
    fresh = _call(world, idempotency="mkt4-other-key")
    assert fresh.status_code == 429, _detail(fresh)
    assert _task_count(world) == 1


def test_the_stream_route_is_refused_before_it_opens():
    world = _setup("stream", approved=False)

    response = client.post(
        "/v1/tasks/stream",
        headers={"Authorization": f"Bearer {world['api_key']}"},
        json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
    )
    assert response.status_code == 403, _detail(response)
    assert "marketplace refusal" in _detail(response)
    assert "text/event-stream" not in response.headers.get("content-type", "")
    assert _task_count(world) == 0


def test_the_coding_stream_route_is_refused_before_its_task_row_exists(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "mkt4-coding-opencode")
    monkeypatch.setattr(settings, "opencode_timeout_seconds", 3)
    monkeypatch.setattr(settings, "opencode_health_timeout_seconds", 1)
    monkeypatch.setattr(type(settings), "task_max_attempts_seconds", property(lambda self: 2), raising=False)
    (tmp_path / "mkt4-coding-agent").mkdir()
    world = _setup("coding", approved=False)
    configured = client.patch(
        f"/v1/admin/agents/{world['agent_id']}/coding-runtime",
        headers=ADMIN,
        json={"workspace_path": "mkt4-coding-agent", "opencode_url": "http://mkt4-coding-opencode:4096"},
    )
    assert configured.status_code == 200, configured.text

    with patch("app.routes.tasks.execute_task_by_id.apply_async"):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "coding"},
        )
    assert response.status_code == 403, _detail(response)
    assert "marketplace refusal" in _detail(response)
    assert _task_count(world) == 0


def test_switching_the_gate_off_restores_every_call_without_a_subscription():
    world = _setup("gateoff", approved=False)
    assert _call(world).status_code == 403

    settings.marketplace_gate_enabled = False
    try:
        _ok(world)
    finally:
        settings.marketplace_gate_enabled = True

    assert _call(world).status_code == 403, "the switch only stands the refusals down while it is off"
    assert _task_count(world) == 1


def test_the_admin_quota_routes_refuse_tenant_and_anonymous_callers():
    world = _setup("authz")
    body = {"tenant_id": world["tenant_id"], "product_id": world["product_id"], "period": "day", "max_requests": 1}
    for key in (world["api_key"], None):
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        assert client.put("/v1/admin/marketplace/quotas", headers=headers, json=body).status_code == 401
        assert client.get("/v1/admin/marketplace/quotas", headers=headers).status_code == 401
        assert client.delete("/v1/admin/marketplace/quotas", headers=headers, params=body).status_code == 401
    assert client.get("/v1/marketplace/offerings", headers=ADMIN).status_code == 403


def test_quota_writes_name_every_target_they_cannot_resolve():
    world = _setup("validation")
    unknown_tenant = client.put(
        "/v1/admin/marketplace/quotas",
        headers=ADMIN,
        json={"tenant_id": "no-such-tenant", "product_id": world["product_id"], "period": "day", "max_requests": 1},
    )
    assert unknown_tenant.status_code == 422, _detail(unknown_tenant)
    assert "is not a row in tenants" in _detail(unknown_tenant)

    unknown_product = client.put(
        "/v1/admin/marketplace/quotas",
        headers=ADMIN,
        json={"tenant_id": world["tenant_id"], "product_id": "no-such-product", "period": "day", "max_requests": 1},
    )
    assert unknown_product.status_code == 422, _detail(unknown_product)
    assert "is not a row in model_products" in _detail(unknown_product)

    bad_period = _put_quota(world, "week", max_requests=1)
    assert bad_period.status_code == 422, _detail(bad_period)
    assert "'day' or 'month'" in _detail(bad_period), "the body must reject a window by naming both"

    no_dimension = client.put(
        "/v1/admin/marketplace/quotas",
        headers=ADMIN,
        json={"tenant_id": world["tenant_id"], "product_id": world["product_id"], "period": "day"},
    )
    assert no_dimension.status_code == 422, _detail(no_dimension)
    for column in ("max_requests", "max_total_tokens", "max_cost_minor_units"):
        assert column in _detail(no_dimension)

    assert _put_quota(world, "day", max_requests=-1).status_code == 422

    missing = _delete_quota(world, "month")
    assert missing.status_code == 404, _detail(missing)
    assert "no row in quota_policies caps tenant" in _detail(missing)
    bad_delete = _delete_quota(world, "hour")
    assert bad_delete.status_code == 422, _detail(bad_delete)
    assert "is not a quota period; use one of: day, month" in _detail(bad_delete)


def test_the_database_itself_refuses_a_second_row_or_an_out_of_shape_ceiling():
    world = _setup("shape")
    assert _put_quota(world, "day", max_requests=4).status_code == 201
    row = _get_quotas(tenant_id=world["tenant_id"], product_id=world["product_id"])[0]

    db = SessionLocal()
    try:
        for period, column, value in (("day", "max_requests", 9), ("week", "max_requests", 9), ("day", "max_total_tokens", -1)):
            with pytest.raises(IntegrityError):
                db.add(
                    QuotaPolicy(
                        tenant_id=world["tenant_id"],
                        product_id=world["product_id"],
                        period=period,
                        **{column: value},
                    )
                )
                db.commit()
            db.rollback()
        assert db.query(QuotaPolicy).filter(QuotaPolicy.id == row["id"]).one().max_requests == 4
    finally:
        db.close()
