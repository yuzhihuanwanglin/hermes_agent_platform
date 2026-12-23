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
from app.models import ModelProduct, QuotaPolicy, Task, UsageEvent, utcnow
from app.providers import SPEND_NONE, ModelProviderError
from app.schemas import TaskOut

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


def _vendor(vendor_id: str, models: list[str] | None = None) -> str:
    created = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN,
        json={
            "id": vendor_id,
            "name": f"{vendor_id} 内部名",
            "base_url": "http://vendor.invalid:8099/v1",
            "models": list(models or [PROBE_MODEL]),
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


def _product(vendor_id: str, model_ref: str = PROBE_MODEL) -> str:
    created = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={
            "provider_id": vendor_id,
            "model_ref": model_ref,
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


def _tasks(world: dict) -> list[Task]:
    db = SessionLocal()
    try:
        return (
            db.query(Task)
            .filter(Task.tenant_id == world["tenant_id"])
            .order_by(Task.created_at.asc(), Task.id.asc())
            .all()
        )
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


def test_a_streamed_answer_books_one_row_under_a_task_row_of_its_own():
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

    rows = _tasks(world)
    assert len(rows) == 1, "a streamed answer runs under a task row of its own"
    task = rows[0]
    assert task.status == "succeeded", _detail(response)
    assert task.completed_at is not None, "the row leaves the in-flight set with the answer"
    assert task.result["output"] == "first half second half"
    assert task.result["streamed"] is True
    assert task.config_snapshot["marketplace_product_id"] == world["product_id"]

    events = _events(world)
    assert len(events) == 1, "a streamed answer must reach the ledger exactly once"
    row = events[0]
    assert row.task_id == task.id, "the ledger row names the in-flight row it replaced"
    assert row.product_id == world["product_id"]
    assert row.provider_name == world["vendor_id"]
    assert row.attempt_count == 1
    assert row.vendor_reported_usage is False
    assert (row.input_tokens, row.output_tokens, row.total_tokens) == (0, 0, 0)
    assert row.cost_minor_units is None, "an unreported token figure must not book a cost of zero"

    # status and ledger row publish in one commit, so the window reads the call once, not twice
    assert _put_quota(world, "day", max_requests=1).status_code == 201
    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    detail = _detail(refused)
    assert "already holds 1 request(s)" in detail, "a published stream must not count twice"
    assert "booked in usage_events" not in detail, "the streamed row still reads as in flight"


def test_a_stream_that_never_completes_books_nothing_and_spends_no_ceiling():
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

    rows = _tasks(world)
    assert len(rows) == 1, "the admitted row exists so that it can be settled"
    assert rows[0].status == "failed", "an unfinished stream must not stay in the in-flight set"
    assert "before the [DONE] sentinel" in (rows[0].error or "")
    assert rows[0].completed_at is not None

    # settled and unbooked, so a ceiling of 1 is still open for the next call
    assert _put_quota(world, "day", max_requests=1).status_code == 201
    assert _call(world).status_code == ACCEPTED, "a failed stream must not spend the window"


def test_an_in_flight_stream_already_spends_the_ceiling_it_was_admitted_under():
    world = _setup("streaminflight")
    assert _put_quota(world, "day", max_requests=1).status_code == 201
    parked: list[int] = []
    readings: list[str] = []

    async def answer(**_kwargs):
        yield "first half "
        # The vendor is dialing and nothing is booked yet. This is the reading F-1 lost: a second
        # call taken here used to see an empty window and pass.
        refused = _call(world)
        parked.append(refused.status_code)
        readings.append(_detail(refused))
        yield "second half"

    with patch("app.providers.chat_completion_stream", answer):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
        )
    assert response.status_code == 200, _detail(response)
    assert parked == [429], "a streamed call that has not landed yet must still fill the ceiling"
    assert "0 booked in usage_events + 1 task(s) still queued or running" in readings[0]

    # once the answer is published the same single call is what the window holds
    assert len(_events(world)) == 1
    assert _tasks(world)[0].status == "succeeded"


def test_an_error_other_than_the_vendors_releases_the_admitted_stream_row():
    world = _setup("streamabort")
    assert _put_quota(world, "day", max_requests=1).status_code == 201

    async def breaks(**_kwargs):
        yield "half an answer"
        raise RuntimeError("the response body was closed")

    with patch("app.providers.chat_completion_stream", breaks):
        with pytest.raises(RuntimeError, match="response body was closed"):
            client.post(
                "/v1/tasks/stream",
                headers={"Authorization": f"Bearer {world['api_key']}"},
                json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
            )

    assert _events(world) == [], "an answer that never completed books nothing"
    rows = _tasks(world)
    assert len(rows) == 1
    assert rows[0].status == "failed", "the admitted row has to leave the in-flight set on any exit"
    assert "ended before it was published" in (rows[0].error or "")
    assert _call(world).status_code == ACCEPTED, "the released row spends no ceiling"


def test_a_stream_whose_conversation_write_fails_is_still_booked_once():
    world = _setup("streamconv")

    async def answer(**_kwargs):
        yield "a complete answer"

    with patch("app.providers.chat_completion_stream", answer), patch(
        "app.routes.tasks.save_conversation", side_effect=RuntimeError("conversation store is down")
    ):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
        )
    assert response.status_code == 200, _detail(response)
    assert "a complete answer" in response.text

    events = _events(world)
    assert len(events) == 1, "a lost conversation entry may not drop the ledger row for a real call"
    task = _tasks(world)[0]
    assert task.status == "succeeded", "the terminal state publishes before the memory bookkeeping"
    assert task.result["output"] == "a complete answer"


def test_a_cancel_during_a_stream_leaves_the_cancel_terminal_and_books_the_dial():
    world = _setup("streamcancel")

    async def answer(**_kwargs):
        yield "first half "
        rows = _tasks(world)
        assert len(rows) == 1, "the streamed call is admitted as a task row before it dials"
        client.post(
            f"/v1/tasks/{rows[0].id}/cancel",
            headers={"Authorization": f"Bearer {world['api_key']}"},
        )
        yield "second half"

    with patch("app.providers.chat_completion_stream", answer):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
        )
    assert response.status_code == 200, _detail(response)

    events = _events(world)
    assert len(events) == 1, "the dial that happened keeps its quota spend under the 12-23 rule"
    event = events[0]
    assert event.cost_minor_units is None, "the cancelled answer itself stays unbilled"
    assert event.product_id == world["product_id"], "the row is still attributed for reconciliation"
    assert event.vendor_reported_usage is False, "a stream that never sent counters books zero tokens"
    rows = _tasks(world)
    assert rows[0].status == "cancelled", "the cancel stays terminal over a stream that finished anyway"
    assert _put_quota(world, "day", max_requests=1).status_code in (200, 201)
    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    assert "already holds 1 request(s)" in _detail(refused), (
        "the booked dial must now spend the request ceiling"
    )
    assert "booked in usage_events" not in _detail(refused), (
        "the cancelled row left the in-flight set, so the single counted call is the booked row"
    )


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


def _f4_prelude(monkeypatch, tmp_path, slug):
    """A coding-runtime Agent plus a routing rule that hands the prompt to a different vendor.

    ``task_max_attempts_seconds`` is pinned to 2 s because the coding stream waits on that same
    budget: left at its default an admitted stream would poll a row no worker ever picks up for
    the whole Celery budget. Every refusal asserted below is decided on the admission path, seconds
    after the row it counts was stamped, so the 2 s budget cannot be what frees the ceiling.
    """
    import app.routing as routing_module

    runtime_host = f"mkt4-{slug}-opencode"
    workspace = f"mkt4-{slug}-agent"
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", runtime_host)
    monkeypatch.setattr(settings, "opencode_timeout_seconds", 3)
    monkeypatch.setattr(settings, "opencode_health_timeout_seconds", 1)
    monkeypatch.setattr(type(settings), "task_max_attempts_seconds", property(lambda self: 2), raising=False)
    (tmp_path / workspace).mkdir()

    world = _setup(slug)
    configured = client.patch(
        f"/v1/admin/agents/{world['agent_id']}/coding-runtime",
        headers=ADMIN,
        json={"workspace_path": workspace, "opencode_url": f"http://{runtime_host}:4096"},
    )
    assert configured.status_code == 200, configured.text
    # a model the Agent itself never names, so "the row records the routed model" is a reading and
    # not a tautology
    routed_model = "mkt4-f4-routed-model"
    routed_vendor = _vendor(f"mkt4-{slug}-routed", models=[routed_model])
    routed_product = _product(routed_vendor, routed_model)
    _publish(routed_product, [{"audience": "all_tenants"}])
    _approve(world["api_key"], routed_product)
    monkeypatch.setitem(
        routing_module._RULES,
        "model_routes",
        routing_module._compile_model_routes(
            [{"name": "f4-rule", "pattern": "f4trigger", "provider": routed_vendor, "model": routed_model}],
            "unit-test",
        ),
    )
    return world, routed_vendor, routed_model, routed_product


def _assert_routed_selection(task, routed_vendor, routed_model, routed_product):
    snapshot = task.config_snapshot
    assert snapshot["model_provider"] == routed_vendor, "the routing rule's vendor is what got admitted"
    assert snapshot["model"] == routed_model, "the row carries the model the rule chose, not the Agent's"
    assert snapshot["marketplace_product_id"] == routed_product, "the ceiling spent is the routed product's"
    assert snapshot["model_route"]["name"] == "f4-rule"
    assert snapshot["execution_backend"] == "opencode"


def test_an_admitted_coding_stream_announces_the_row_the_rule_chose(monkeypatch, tmp_path):
    """One entry point decides vendor and model for every task route: the stream branch's own row."""
    world, routed_vendor, routed_model, routed_product = _f4_prelude(monkeypatch, tmp_path, "f4stream")
    headers = {"Authorization": f"Bearer {world['api_key']}"}
    quota_of_route = {"tenant_id": world["tenant_id"], "product_id": routed_product}
    assert client.put(
        "/v1/admin/marketplace/quotas", headers=ADMIN, json={**quota_of_route, "period": "day", "max_requests": 2}
    ).status_code == 201

    with (
        patch("app.routes.tasks.execute_task_by_id.apply_async"),
        patch("app.providers.chat_completion", return_value={"output": "noted"}) as answer,
    ):
        streamed = client.post(
            "/v1/tasks/stream",
            headers=headers,
            json={
                "agent_id": world["agent_id"],
                "input": {"prompt": "please f4trigger a code change"},
                "route": "coding",
            },
        )

    assert streamed.status_code == 200, streamed.text[:400]
    assert '"status": "queued"' in streamed.text, "the coding stream announces the row it enqueued"
    assert answer.call_count == 0, "a coding call is handed to the worker, never dialled at enqueue time"
    rows = _tasks(world)
    assert len(rows) == 1, "one admitted coding stream opened exactly one row"
    assert rows[0].status == "queued"
    _assert_routed_selection(rows[0], routed_vendor, routed_model, routed_product)


def test_a_coding_call_spends_the_routed_product_on_both_routes(monkeypatch, tmp_path):
    """The async route's row is what the stream route is refused against, and the refusal is instant.

    The Agent's own vendor keeps a ceiling of 0 throughout, so a coding call that gets through is
    being judged against the routing rule's product -- the same product the next call is refused on.
    """
    world, routed_vendor, routed_model, routed_product = _f4_prelude(monkeypatch, tmp_path, "f4own")
    headers = {"Authorization": f"Bearer {world['api_key']}"}
    prompt = "please f4trigger a code change"

    assert _put_quota(world, "day", max_requests=0).status_code == 201
    with patch("app.providers.chat_completion", return_value={"output": "noted"}):
        blocked = _call(world)
    assert blocked.status_code == 429, _detail(blocked)

    quota_of_route = {"tenant_id": world["tenant_id"], "product_id": routed_product}
    assert client.put(
        "/v1/admin/marketplace/quotas", headers=ADMIN, json={**quota_of_route, "period": "day", "max_requests": 1}
    ).status_code == 201

    with (
        patch("app.routes.tasks.execute_task_by_id.apply_async"),
        patch("app.providers.chat_completion", return_value={"output": "noted"}) as answer,
    ):
        queued = client.post(
            "/v1/tasks",
            headers=headers,
            json={"agent_id": world["agent_id"], "input": {"prompt": prompt}, "route": "coding", "mode": "async"},
        )
        refused = client.post(
            "/v1/tasks/stream",
            headers=headers,
            json={"agent_id": world["agent_id"], "input": {"prompt": prompt}, "route": "coding"},
        )

    assert queued.status_code == 202, _detail(queued)
    assert answer.call_count == 0, "a coding call is handed to the worker, never dialled at enqueue time"
    rows = _tasks(world)
    assert len(rows) == 1, "the refused stream opened no row and the admitted coding call did"
    assert rows[0].status == "queued"
    _assert_routed_selection(rows[0], routed_vendor, routed_model, routed_product)

    detail = _detail(refused)
    assert refused.status_code == 429, detail
    assert "already holds 1 request(s)" in detail
    assert "0 booked in usage_events + 1 task(s) still queued or running" in detail, (
        "both routes read the same in-flight count"
    )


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


# --------------------------------------------------------------------------- #
# Failover attribution: the window a call spends is the window the gate judged,
# not the window belonging to whichever vendor ended up answering.
# --------------------------------------------------------------------------- #


def _with_fallback(slug: str, *, in_price: int, out_price: int) -> dict:
    """The M4 world plus a second vendor reachable only by fallback, priced differently.

    Different prices make a row that billed the wrong window visible in the money figure as well
    as in the two product columns, so an attribution mistake cannot hide behind equal prices.
    """
    world = _setup(slug)
    answering = f"{world['vendor_id']}-b"
    _vendor(answering)
    created = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={
            "provider_id": answering,
            "model_ref": PROBE_MODEL,
            "display_name": f"降级应答 {answering}",
            "summary": "降级扣额验证",
            "category": "probe-failover",
            "input_unit_price": in_price,
            "output_unit_price": out_price,
        },
    )
    assert created.status_code == 201, created.text
    _publish(created.json()["id"], [{"audience": "all_tenants"}])
    linked = client.patch(
        f"/v1/admin/model-providers/{world['vendor_id']}",
        headers=ADMIN,
        json={"fallback_providers": [answering]},
    )
    assert linked.status_code == 200, _detail(linked)
    assert linked.json()["fallback_providers"] == [answering]
    world["answering_vendor_id"] = answering
    world["answering_product_id"] = created.json()["id"]
    return world


def _answer(world: dict) -> dict:
    return {
        "output": "answered by the fallback",
        "model": PROBE_MODEL,
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        "provider": world["answering_vendor_id"],
    }


def _post_task(world: dict):
    return client.post(
        "/v1/tasks",
        headers={"Authorization": f"Bearer {world['api_key']}"},
        json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "mode": "sync"},
    )


def _book_row(world: dict, *, product_id: str, charged: str | None, vendor_id: str) -> None:
    """Write one ledger row directly, the way history looks before or after a rule change."""
    db = SessionLocal()
    try:
        db.add(
            UsageEvent(
                tenant_id=world["tenant_id"],
                product_id=product_id,
                charged_product_id=charged,
                provider_name=vendor_id,
                model_ref=PROBE_MODEL,
                input_tokens=10,
                output_tokens=5,
                total_tokens=15,
                vendor_reported_usage=True,
                cost_minor_units=1,
                latency_ms=1,
                attempt_count=1,
                created_at=utcnow(),
            )
        )
        db.commit()
    finally:
        db.close()


def test_a_failover_answer_is_charged_to_the_product_the_gate_judged():
    world = _with_fallback("foattr", in_price=3_000_000, out_price=4_000_000)

    # spend=SPEND_NONE: since ledger §21.46 K1 only a provably unbilled primary failure may fail
    # over, and "the primary was never reached" is the scenario these three cases describe.
    with patch("app.providers.chat_completion", side_effect=[ModelProviderError("primary is down", spend=SPEND_NONE), _answer(world)]):
        response = _post_task(world)

    assert response.status_code == ACCEPTED, _detail(response)
    assert response.json()["status"] == "succeeded", response.json().get("error")

    rows = _events(world)
    assert len(rows) == 1, "one call books one row whatever vendor answered"
    row = rows[0]
    assert row.product_id == world["answering_product_id"], "the cost follows the vendor that answered"
    assert row.charged_product_id == world["product_id"], "the window follows the product the gate judged"
    assert row.provider_name == world["answering_vendor_id"]
    assert row.attempt_count == 2, "both vendor calls are visible even though one row was booked"
    # price_unit is 1_000_000, so the fallback's own prices give 10*3 + 5*4 minor units.
    assert row.cost_minor_units == 50, "the money figure is read from the answering product"

    assert _put_quota(world, "day", max_requests=1).status_code in (200, 201)
    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    assert "already holds 1 request(s)" in _detail(refused)
    assert world["product_id"] in _detail(refused), "the refusal names the judged product"
    assert len(_events(world)) == 1, "a call refused at the gate books nothing"


def test_a_window_counts_the_charged_product_and_a_legacy_row_falls_back_to_its_own():
    world = _setup("coattribution")
    answering = f"{world['vendor_id']}-b"
    _vendor(answering)
    b_product = _product(answering)
    _publish(b_product, [{"audience": "all_tenants"}])
    _approve(world["api_key"], b_product)

    # one row that answered on the fallback vendor but was charged to the judged product, plus one
    # row written before the attribution column existed, which names only the answering product.
    _book_row(world, product_id=b_product, charged=world["product_id"], vendor_id=answering)
    _book_row(world, product_id=b_product, charged=None, vendor_id=answering)

    assert _put_quota(world, "day", max_requests=1).status_code in (200, 201)
    judged = _call(world)
    assert judged.status_code == 429, _detail(judged)
    assert "already holds 1 request(s)" in _detail(judged), "only the attributed row counts here"

    agent_b = _agent(world["api_key"], answering, "MKT4 coattribution fallback agent")
    claimed = client.put(
        "/v1/admin/marketplace/quotas",
        headers=ADMIN,
        json={"tenant_id": world["tenant_id"], "product_id": b_product, "period": "day", "max_requests": 1},
    )
    assert claimed.status_code in (200, 201), _detail(claimed)
    answering_window = _call({**world, "agent_id": agent_b, "product_id": b_product})
    assert answering_window.status_code == 429, _detail(answering_window)
    assert "already holds 1 request(s)" in _detail(answering_window), "the row charged elsewhere is not counted"
    assert b_product in _detail(answering_window)


def test_a_streamed_failover_books_the_judged_product_once():
    world = _with_fallback("fstream", in_price=3_000_000, out_price=4_000_000)
    calls: list[str] = []

    async def answer(**_kwargs):
        calls.append(_kwargs.get("credentials").provider_id)
        if len(calls) == 1:
            raise ModelProviderError("primary streamed nothing", spend=SPEND_NONE)
            yield ""
        yield "fallback answer"

    with patch("app.providers.chat_completion_stream", answer):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": f"Bearer {world['api_key']}"},
            json={"agent_id": world["agent_id"], "input": {"prompt": "Hello"}, "route": "assistant"},
        )

    assert response.status_code == 200, _detail(response)
    assert "fallback answer" in response.text
    assert calls == [world["vendor_id"], world["answering_vendor_id"]], "the switch runs before any chunk lands"

    rows = _events(world)
    assert len(rows) == 1, "a streamed failover books exactly one row"
    assert rows[0].task_id == _tasks(world)[0].id, "the row points at the streamed call it booked"
    assert rows[0].product_id == world["answering_product_id"]
    assert rows[0].charged_product_id == world["product_id"]
    assert rows[0].provider_name == world["answering_vendor_id"]
    assert rows[0].attempt_count == 2

    assert _put_quota(world, "day", max_requests=1).status_code in (200, 201)
    refused = _call(world)
    assert refused.status_code == 429, _detail(refused)
    assert "already holds 1 request(s)" in _detail(refused), "the streamed row spends the judged window"
    assert "booked in usage_events" not in _detail(refused), "two dials must not spend two requests"
    assert _tasks(world)[0].result["provider_attempts"][-1]["outcome"] == "succeeded"


def test_a_product_withdrawn_mid_call_keeps_the_attribution_the_gate_stamped():
    world = _with_fallback("fmidflight", in_price=3_000_000, out_price=4_000_000)
    seen: list[int] = []

    def fake(**_kwargs):
        seen.append(1)
        if len(seen) == 1:
            # The shelf changes while the call is in flight, which is what an operator does between
            # admission and booking; the row written afterwards must still follow the snapshot.
            db = SessionLocal()
            try:
                row = db.query(ModelProduct).filter(ModelProduct.id == world["product_id"]).one()
                row.enabled = False
                db.commit()
            finally:
                db.close()
            raise ModelProviderError("primary is down", spend=SPEND_NONE)
        return _answer(world)

    with patch("app.providers.chat_completion", side_effect=fake):
        response = _post_task(world)

    assert response.status_code == ACCEPTED, _detail(response)
    assert len(seen) == 2, "the fallback answered after the judged vendor failed"
    row = _events(world)[0]
    assert row.charged_product_id == world["product_id"], "the row keeps the product admission judged"

    # the withdrawal really landed: the next call is no longer judged, so it carries no attribution
    # at all and only names the answering product. Without this contrast the assertion above could
    # be read as a gate that never looked at the shelf.
    later = _ok(world)
    assert later.status_code == ACCEPTED
    rows = _events(world)
    assert len(rows) == 2
    assert rows[1].charged_product_id is None, "a call the gate did not judge is charged to nothing"
    assert rows[1].product_id == world["product_id"], "an enabled-off product still bills its own row"


def test_the_body_a_tenant_reads_names_no_admission_stamp_and_no_credential():
    world = _setup("bodykeys")
    created = _ok(world)
    snapshot = created.json()["config_snapshot"]

    # what the caller needs to interpret its own call
    assert snapshot["model_provider"] == world["vendor_id"]
    assert snapshot["model"] == PROBE_MODEL
    assert snapshot["model_api_key_configured"] is False
    # what belongs to the platform: the product the gate judged against, the credential the worker
    # dials with, and the runtime addressing of the Agent
    for internal in ("marketplace_product_id", "model_api_key_encrypted", "opencode_base_url", "coding_workspace"):
        assert internal not in snapshot, f"{internal} is an internal snapshot key"

    stored = _tasks(world)[0].config_snapshot
    assert stored["marketplace_product_id"] == world["product_id"], "the row still books the judged product"
    assert "model_api_key_encrypted" in stored, "the worker still reads the credential from the row"

    # the read paths project the same way as the enqueue response
    again = client.get(f"/v1/tasks/{created.json()['id']}", headers={"Authorization": f"Bearer {world['api_key']}"})
    assert again.status_code == 200, again.text
    assert "marketplace_product_id" not in again.json()["config_snapshot"]


def test_a_snapshot_key_nobody_listed_is_not_visible_by_default():
    """The projection lists what may leave the API, so a key added later is hidden until named."""
    projected = TaskOut.model_validate(
        {
            "id": "task-1",
            "tenant_id": "tenant-1",
            "agent_id": "agent-1",
            "status": "succeeded",
            "mode": "sync",
            "priority": 50,
            "input": {},
            "progress": 100,
            "webhook_url": None,
            "result": None,
            "error": None,
            "config_snapshot": {
                "model": PROBE_MODEL,
                "model_tier": "standard",
                "a_key_invented_next_release": "internal value",
                "marketplace_product_id": "product-1",
                "model_api_key_encrypted": "a-fernet-blob",
            },
        }
    )
    assert projected.config_snapshot == {
        "model": PROBE_MODEL,
        "model_tier": "standard",
        "model_api_key_configured": True,
    }
