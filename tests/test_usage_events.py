"""Usage ledger tests: the write path books one row per billed call, and never breaks a task."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.execution import execute_task
from app.main import app
from app.models import Agent, ModelProduct, ModelProvider, Task, Tenant, UsageEvent
from app.observability import render_prometheus
from app.providers import ModelProviderError
from app.security import api_key_hash
from app.usage import (
    answering_provider,
    attempted_vendor_calls,
    normalize_usage,
    record_call_usage,
    record_usage_event,
)

client = TestClient(app)


def _seed_tenant_and_agent(api_key: str, name: str) -> str:
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": name, "api_key": api_key, "concurrency_limit": 10},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"name": f"{name} agent", "model": "gpt-4o-mini"},
    )
    assert agent.status_code == 201
    return agent.json()["id"]


def _run_sync_task(api_key: str, agent_id: str, provider_result: dict, idempotency_key: str):
    with patch("app.providers.chat_completion", return_value=provider_result):
        return client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": idempotency_key},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "sync"},
        )


def _events_for(task_id: str) -> list[UsageEvent]:
    db = SessionLocal()
    try:
        return db.query(UsageEvent).filter(UsageEvent.task_id == task_id).order_by(
            UsageEvent.created_at
        ).all()
    finally:
        db.close()


def test_success_books_one_usage_event_from_reported_counters():
    api_key = "usage-ledger-key-123456"
    agent_id = _seed_tenant_and_agent(api_key, "Usage Ledger Tenant")
    response = _run_sync_task(
        api_key,
        agent_id,
        {
            "output": "[gpt-4o-mini] Hi",
            "model": "gpt-4o-mini",
            "usage": {"prompt_tokens": 2, "completion_tokens": 4, "total_tokens": 6},
            "provider": "openai-compatible",
        },
        "usage-1",
    )
    assert response.status_code == 202
    task = response.json()
    assert task["status"] == "succeeded"

    events = _events_for(task["id"])
    assert len(events) == 1
    event = events[0]
    assert (event.input_tokens, event.output_tokens, event.total_tokens) == (2, 4, 6)
    assert event.vendor_reported_usage is True
    assert event.attempt_count == 1
    assert event.tenant_id == task["tenant_id"]
    assert event.model_ref == "gpt-4o-mini"
    assert event.product_id is None
    assert event.cost_minor_units is None
    assert event.latency_ms >= 0
    assert event.provider_name == "platform"


def test_missing_vendor_counters_book_zero_tokens_and_stay_visible():
    api_key = "usage-ledger-key-654321"
    agent_id = _seed_tenant_and_agent(api_key, "Usage Silence Tenant")
    response = _run_sync_task(
        api_key,
        agent_id,
        {"output": "[gpt-4o-mini] Hi", "model": "gpt-4o-mini", "usage": {}, "provider": "platform"},
        "usage-2",
    )
    assert response.status_code == 202
    task = response.json()

    events = _events_for(task["id"])
    assert len(events) == 1
    event = events[0]
    assert (event.input_tokens, event.output_tokens, event.total_tokens) == (0, 0, 0)
    assert event.vendor_reported_usage is False


def test_usage_write_failure_never_fails_the_task_it_describes():
    api_key = "usage-ledger-key-abcabc"
    agent_id = _seed_tenant_and_agent(api_key, "Usage Write Failure Tenant")

    def refuse_to_write(db, values):
        raise RuntimeError("simulated ledger outage")

    with patch("app.usage._insert_event", side_effect=refuse_to_write):
        response = _run_sync_task(
            api_key,
            agent_id,
            {
                "output": "[gpt-4o-mini] Hi",
                "model": "gpt-4o-mini",
                "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
                "provider": "platform",
            },
            "usage-3",
        )
    assert response.status_code == 202
    task = response.json()
    assert task["status"] == "succeeded"
    assert task["result"]["usage"] == {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
    assert _events_for(task["id"]) == []


def test_a_failed_conversation_write_keeps_the_ledger_row_and_the_terminal_state():
    api_key = "usage-ledger-key-f2f2f2"
    agent_id = _seed_tenant_and_agent(api_key, "Conversation Outage Tenant")
    dials: list[int] = []

    def answer(**_kwargs):
        dials.append(1)
        return {
            "output": "[gpt-4o-mini] Hi",
            "model": "gpt-4o-mini",
            "usage": {"prompt_tokens": 2, "completion_tokens": 4, "total_tokens": 6},
            "provider": "platform",
        }

    with patch("app.providers.chat_completion", side_effect=answer), patch(
        "app.execution.save_conversation", side_effect=RuntimeError("conversation store is down")
    ):
        response = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "sync"},
        )
    assert response.status_code == 202, response.text
    task = response.json()
    assert task["status"] == "succeeded", "a lost memory entry may not read as a failed vendor call"

    events = _events_for(task["id"])
    assert len(events) == 1, "the ledger row publishes with the terminal state, before the memory write"
    assert events[0].total_tokens == 6
    assert dials == [1], "the bookkeeping failure must not make the worker dial the vendor again"


def test_answering_vendor_and_billed_attempts_come_from_the_ledger():
    assert answering_provider("platform", [{"provider": "amd", "outcome": "succeeded"}]) == "amd"
    assert answering_provider(
        "platform",
        [{"provider": "amd", "outcome": "failed"}, {"provider": "volcengine", "outcome": "succeeded"}],
    ) == "volcengine"
    assert answering_provider("platform", [{"provider": "amd", "outcome": "pending"}]) == "platform"
    assert answering_provider(None, None) == "unknown"
    assert answering_provider("x", [{"provider": "y" * 90, "outcome": "succeeded"}]) == "y" * 60

    attempts = [
        {"outcome": "succeeded"},
        {"outcome": "failed"},
        {"outcome": "skipped"},
        {"outcome": "pending"},
        "not-a-dict",
    ]
    assert attempted_vendor_calls(attempts) == 2
    assert attempted_vendor_calls(None) == 0


def test_normalize_usage_maps_vendor_shapes_without_estimating():
    assert normalize_usage({"prompt_tokens": 7, "completion_tokens": 5, "total_tokens": 12}) == {
        "input_tokens": 7,
        "output_tokens": 5,
        "total_tokens": 12,
        "vendor_reported_usage": True,
    }
    assert normalize_usage({"input": 3, "output": 4, "reasoning": 9}) == {
        "input_tokens": 3,
        "output_tokens": 4,
        "total_tokens": 7,
        "vendor_reported_usage": True,
    }
    assert normalize_usage({"total_tokens": 10}) == {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 10,
        "vendor_reported_usage": True,
    }
    assert normalize_usage(None) == {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "vendor_reported_usage": False,
    }
    assert normalize_usage({"prompt_tokens": True, "completion_tokens": -2, "total_tokens": "9"}) == {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "vendor_reported_usage": False,
    }


def test_a_worker_retry_books_only_the_attempt_that_answered():
    """The worker's own call shape: attempt 1 fails with nothing booked, attempt 2 books one row."""
    api_key = "usage-ledger-key-retry-1"
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Retry Ledger Tenant", "api_key": api_key, "concurrency_limit": 10},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"name": "Retry Ledger Agent", "model": "gpt-4o-mini", "memory_mode": "none"},
    )
    assert agent.status_code == 201, agent.text
    agent_id = agent.json()["id"]

    with patch("app.routes.tasks.execute_task_by_id.apply_async"):
        created = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": "retry-1"},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "async"},
        )
    assert created.status_code == 202, created.text
    task_id = created.json()["id"]
    assert created.json()["status"] == "queued"

    dials: list[str] = []

    def flaky(**_kwargs):
        dials.append("dialed")
        if len(dials) == 1:
            raise RuntimeError("vendor refused the first attempt")
        return {
            "output": "[gpt-4o-mini] Hi",
            "model": "gpt-4o-mini",
            "usage": {"prompt_tokens": 2, "completion_tokens": 4, "total_tokens": 6},
            "provider": "platform",
        }

    def run_attempt(number: int, terminal: bool):
        db = SessionLocal()
        try:
            row = db.query(Task).filter(Task.id == task_id).one()
            owner = db.query(Agent).filter(Agent.id == agent_id).one()
            return execute_task(db, row, owner, re_raise=True, attempt=number, terminal=terminal)
        finally:
            db.close()

    with patch("app.providers.chat_completion", side_effect=flaky):
        with pytest.raises((RuntimeError, ModelProviderError)):
            run_attempt(1, False)
        assert _events_for(task_id) == [], "an unanswered attempt must not reach the ledger"
        db = SessionLocal()
        try:
            between = db.query(Task).filter(Task.id == task_id).one()
            assert between.status == "running", "a retry is still in flight, so no terminal status yet"
            assert between.completed_at is None
        finally:
            db.close()
        assert run_attempt(2, True) is True

    events = _events_for(task_id)
    assert len(events) == 1, "the retry stacks no second row beside a row the failure never wrote"
    assert events[0].task_id == task_id
    assert events[0].attempt_count == 1, "only the dials of the answering attempt are booked"
    assert events[0].total_tokens == 6

    db = SessionLocal()
    try:
        done = db.query(Task).filter(Task.id == task_id).one()
    finally:
        db.close()
    assert done.status == "succeeded"
    assert done.completed_at is not None
    assert done.result["metrics"]["attempt"] == 2
    assert len(dials) == 2, "one dial per attempt: the retry re-dials once, not twice"


def _ledger_task(agent_id: str) -> str:
    """A task row on its own, so the write point can be driven twice deliberately."""
    db = SessionLocal()
    try:
        agent = db.get(Agent, agent_id)
        task = Task(tenant_id=agent.tenant_id, agent_id=agent.id, mode="sync", status="succeeded")
        db.add(task)
        db.commit()
        return task.id
    finally:
        db.close()


def _book_once(task_id: str, *, tokens: int = 3) -> bool:
    """One committed call of the write point, which is what a delivery that answered does."""
    db = SessionLocal()
    try:
        task = db.get(Task, task_id)
        booked = record_usage_event(
            db,
            task,
            reported_provider="platform",
            model_ref="platform/gpt-4o-mini",
            usage={"prompt_tokens": tokens, "completion_tokens": 0, "total_tokens": tokens},
            provider_attempts=[{"provider": "platform", "outcome": "succeeded"}],
            duration_ms=5,
        )
        db.commit()
        return booked
    finally:
        db.close()


def test_a_redelivery_reports_success_without_touching_the_write_point():
    agent_id = _seed_tenant_and_agent("usage-ledger-key-r3d3l", "Redelivery Ledger Tenant")
    task_id = _ledger_task(agent_id)
    assert _book_once(task_id) is True

    def explode(*_args, **_kwargs):
        raise AssertionError("a redelivery must not attempt a second insert")

    with patch("app.usage._insert_event", side_effect=explode):
        assert _book_once(task_id, tokens=99) is True

    events = _events_for(task_id)
    assert len(events) == 1, f"a redelivery booked {len(events)} rows"
    assert events[0].total_tokens == 3, "the booked figures were rewritten"


def test_the_conflict_path_is_a_success_only_when_a_row_is_on_file():
    """The index, not the reading, is the guarantee: a worker that committed first still leaves one row."""
    from app import usage as usage_module

    agent_id = _seed_tenant_and_agent("usage-ledger-key-c0nfl1", "Conflict Ledger Tenant")
    task_id = _ledger_task(agent_id)
    real_insert = usage_module._insert_event

    def commit_then_refuse(db, values):
        real_insert(db, values)
        raise IntegrityError("INSERT INTO usage_events", {}, RuntimeError("unique violation"))

    with patch("app.usage._insert_event", side_effect=commit_then_refuse):
        assert _book_once(task_id) is True
    assert len(_events_for(task_id)) == 1


def test_an_unrelated_integrity_failure_is_filed_as_a_failed_write():
    """Swallowing every IntegrityError would report a booked call that no quota window decremented."""
    agent_id = _seed_tenant_and_agent("usage-ledger-key-f4lse1", "Foreign Key Ledger Tenant")
    task_id = _ledger_task(agent_id)

    def break_a_constraint(*_args, **_kwargs):
        raise IntegrityError("INSERT INTO usage_events", {}, RuntimeError("foreign key violation"))

    with patch("app.usage._insert_event", side_effect=break_a_constraint):
        assert _book_once(task_id) is False
    assert _events_for(task_id) == []


# --- the two ``/metrics`` counters that ride the ledger row (M5) ----------------------------------

def _usage_counters() -> dict[str, float]:
    """Every ``hermes_usage_*`` line as its rendered label set mapped to a number.

    The endpoint sums these two figures out of ``usage_events`` itself, so this reads the surface an
    operator scrapes and it holds for a booking this process never made. The values are cumulative,
    which is why every expectation below is written as a delta against a reading taken beforehand.
    """
    lines = {}
    body = client.get("/metrics", headers={"Authorization": "Bearer change-me"}).text
    for line in body.splitlines():
        if line.startswith("hermes_usage_"):
            rendered, _, value = line.rpartition(" ")
            lines[rendered] = float(value)
    return lines


def _metered_world(slug: str) -> dict:
    """A vendor, one product with a complete price, and a tenant of its own.

    At ``price_unit`` 1_000_000, one minor unit per input token and two per output token, a 6/4 call
    costs 14 minor units -- the figure every expectation below is written against.
    """
    db = SessionLocal()
    try:
        vendor = ModelProvider(
            id=f"m5c-{slug}-vendor", name=f"m5c {slug}", models=["metered-model"], api_key_encrypted=None
        )
        db.add(vendor)
        db.flush()
        product = ModelProduct(
            id=f"m5c-{slug}-product",
            provider_id=vendor.id,
            model_ref="metered-model",
            display_name=f"Metered {slug}",
            input_unit_price=1_000_000,
            output_unit_price=2_000_000,
            currency="USD",
        )
        tenant = Tenant(id=f"m5c-{slug}-tenant", name=f"Metered {slug}", api_key=api_key_hash(f"m5c-{slug}-key"))
        db.add_all([product, tenant])
        db.commit()
        labels = f'product="{product.id}",provider="{vendor.id}"'
        return {
            "vendor_id": vendor.id,
            "tenant_id": tenant.id,
            "product_id": product.id,
            "tokens": f"hermes_usage_tokens_total{{{labels}}}",
            "cost": f"hermes_usage_cost_minor_units_total{{{labels}}}",
        }
    finally:
        db.close()


def _book(db, world, *, tokens: int = 6, output: int = 4) -> bool:
    return record_call_usage(
        db,
        tenant_id=world["tenant_id"],
        task_id=None,
        reported_provider=world["vendor_id"],
        model_ref="metered-model",
        usage={"prompt_tokens": tokens, "completion_tokens": output, "total_tokens": tokens + output},
        provider_attempts=[{"provider": world["vendor_id"], "outcome": "succeeded"}],
        duration_ms=5,
    )


def test_the_meter_reads_the_rows_the_ledger_holds_whatever_booked_them():
    world = _metered_world("commit")
    before = _usage_counters()
    db = SessionLocal()
    try:
        assert _book(db, world) is True
        db.commit()
    finally:
        db.close()
    booked = _usage_counters()
    assert booked[world["tokens"]] - before.get(world["tokens"], 0.0) == 10.0
    assert booked[world["cost"]] - before.get(world["cost"], 0.0) == 14.0
    # The uncommitted and rolled-back halves of this claim are graded on PostgreSQL in
    # ``tests/test_postgres_paths.py``: pysqlite commits what a ``begin_nested()`` write flushed, so on
    # this engine a reader sees the row before the caller commits, whichever way the meter is written.


def test_an_unattributed_call_books_tokens_and_reads_a_zero_cost_line():
    """A call no listing covers has no money figure; the counter says zero and the board says why."""
    world = _metered_world("unlisted")
    unlisted = 'hermes_usage_tokens_total{product="unlisted",provider="' + world["vendor_id"] + '"}'
    unlisted_cost = 'hermes_usage_cost_minor_units_total{product="unlisted",provider="' + world["vendor_id"] + '"}'
    before = _usage_counters()
    db = SessionLocal()
    try:
        booked = record_call_usage(
            db,
            tenant_id=world["tenant_id"],
            task_id=None,
            reported_provider=world["vendor_id"],
            model_ref="no-such-model",
            usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            provider_attempts=[{"provider": world["vendor_id"], "outcome": "succeeded"}],
            duration_ms=5,
        )
        db.commit()
    finally:
        db.close()
    assert booked is True
    after = _usage_counters()
    assert after[unlisted] - before.get(unlisted, 0.0) == 5.0
    assert after[unlisted_cost] - before.get(unlisted_cost, 0.0) == 0.0, (
        "a row with no booked cost must not add to the amount counter"
    )


def test_a_refused_duplicate_leaves_the_meter_at_the_accepted_row():
    """The savepoint raises before the row is carried, so a write the database refused is never metered."""
    from app import usage as usage_module

    world = _metered_world("refused")
    values = {
        "id": "00000000-0000-0000-0000-000000000531",
        "tenant_id": world["tenant_id"],
        "task_id": None,
        "product_id": world["product_id"],
        "charged_product_id": None,
        "provider_name": world["vendor_id"],
        "model_ref": "metered-model",
        "input_tokens": 6,
        "output_tokens": 4,
        "total_tokens": 10,
        "vendor_reported_usage": True,
        "cost_minor_units": 14,
        "latency_ms": 5,
        "attempt_count": 1,
    }
    db = SessionLocal()
    before = _usage_counters()
    try:
        usage_module._insert_event(db, values)
        db.commit()
        accepted = _usage_counters()
        assert accepted[world["tokens"]] - before.get(world["tokens"], 0.0) == 10.0
        with pytest.raises(IntegrityError):
            usage_module._insert_event(db, values)
        db.rollback()
    finally:
        db.close()
    assert _usage_counters() == accepted, "the refused duplicate moved the meter anyway"


def test_the_meter_needs_no_increment_from_the_process_that_books():
    """The worker books rows in its own process, so the figure may not live only in this one.

    A booking through the funnel leaves the in-process counter map untouched, yet ``/metrics`` still
    reports it: the reading is summed out of the ledger, which is the only shape that survives both a
    second process and a container restart.
    """
    world = _metered_world("cross-process")
    before = _usage_counters()
    db = SessionLocal()
    try:
        assert _book(db, world) is True
        db.commit()
    finally:
        db.close()
    assert "hermes_usage_" not in render_prometheus(), "the booking was metered into this process instead"
    booked = _usage_counters()
    assert booked[world["tokens"]] - before.get(world["tokens"], 0.0) == 10.0
    assert booked[world["cost"]] - before.get(world["cost"], 0.0) == 14.0


def test_the_first_booked_row_wins_from_either_exit_order():
    """A cancel exit and a redelivered answer race the same task row; the ledger keeps one line."""
    agent_id = _seed_tenant_and_agent("usage-ledger-key-cxl02", "Race Ledger Tenant")
    cancel_first = _ledger_task(agent_id)
    db = SessionLocal()
    try:
        task = db.get(Task, cancel_first)
        assert record_usage_event(
            db,
            task,
            reported_provider="platform",
            model_ref="gpt-4o-mini",
            usage={"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
            provider_attempts=[{"provider": "platform", "outcome": "failed"}],
            duration_ms=5,
            billable=False,
        ) is True
        db.commit()
    finally:
        db.close()
    assert _book_once(cancel_first, tokens=9) is True
    events = _events_for(cancel_first)
    assert len(events) == 1, f"the two exits booked {len(events)} rows for one call"
    assert events[0].total_tokens == 3, "the later exit must not rewrite the figures of the first row"

    answer_first = _ledger_task(agent_id)
    assert _book_once(answer_first, tokens=4) is True
    db = SessionLocal()
    try:
        task = db.get(Task, answer_first)
        assert record_usage_event(
            db,
            task,
            reported_provider="platform",
            model_ref="gpt-4o-mini",
            usage={"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
            provider_attempts=[{"provider": "platform", "outcome": "failed"}],
            duration_ms=5,
            billable=False,
        ) is True
        db.commit()
    finally:
        db.close()
    events = _events_for(answer_first)
    assert len(events) == 1, f"the two exits booked {len(events)} rows for one call"
    assert events[0].total_tokens == 4, "the cancelled exit must not overwrite the answered row"


def _set_task_cancelled(task_id: str) -> None:
    local = SessionLocal()
    try:
        row = local.get(Task, task_id)
        row.status = "cancelled"
        local.commit()
    finally:
        local.close()


def _run_worker_attempt(task_id: str, agent_id: str) -> bool:
    db = SessionLocal()
    try:
        row = db.query(Task).filter(Task.id == task_id).one()
        owner = db.query(Agent).filter(Agent.id == agent_id).one()
        return execute_task(db, row, owner)
    finally:
        db.close()


def _queue_async_task(api_key: str, agent_id: str, idempotency: str) -> str:
    with patch("app.routes.tasks.execute_task_by_id.apply_async"):
        created = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": idempotency},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "async"},
        )
    assert created.status_code == 202, created.text
    return created.json()["id"]


def test_a_cancel_after_the_dial_books_one_uncosted_row_on_the_task_path():
    """Worker path under the owner's 12-23 cancel rule: the answered dial spends its count, unbilled."""
    api_key = "usage-ledger-key-cxl03"
    agent_id = _seed_tenant_and_agent(api_key, "Worker Cancel Ledger Tenant")
    answer = {
        "output": "[gpt-4o-mini] Hi",
        "model": "gpt-4o-mini",
        "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        "provider": "platform",
    }
    dialled = _queue_async_task(api_key, agent_id, "cancel-dialled")

    def answer_then_cancel(**_kwargs):
        _set_task_cancelled(dialled)
        return answer

    with patch("app.providers.chat_completion", side_effect=answer_then_cancel):
        assert _run_worker_attempt(dialled, agent_id) is False
    events = _events_for(dialled)
    assert len(events) == 1, "the dial that happened must spend the request count"
    assert events[0].cost_minor_units is None, "the cancelled answer is still not billed"
    assert (events[0].input_tokens, events[0].output_tokens, events[0].total_tokens) == (3, 2, 5)
    assert events[0].attempt_count == 1

    queued = _queue_async_task(api_key, agent_id, "cancel-before-dial")
    _set_task_cancelled(queued)
    dials: list[str] = []
    with patch(
        "app.providers.chat_completion",
        side_effect=lambda **_kw: dials.append("dialed") or answer,
    ):
        assert _run_worker_attempt(queued, agent_id) is False
    assert dials == [], "a cancelled row must not be dialled at all"
    assert _events_for(queued) == [], "no dial, no row: the queued refund stays a refund"


def test_a_cancel_seen_as_an_error_books_from_the_ledger_the_chain_carried():
    """The cancel landed as a stopped chain, not a checked exit: the error still names the dial."""
    api_key = "usage-ledger-key-cxl04"
    agent_id = _seed_tenant_and_agent(api_key, "Chain Cancel Tenant")
    task_id = _queue_async_task(api_key, agent_id, "cancel-chain-stop")

    def refuse_after_cancel(**_kwargs):
        _set_task_cancelled(task_id)
        raise ModelProviderError("upstream refused before serving", spend="no_spend")

    with patch("app.providers.chat_completion", side_effect=refuse_after_cancel):
        assert _run_worker_attempt(task_id, agent_id) is False
    events = _events_for(task_id)
    assert len(events) == 1, "the attempt that reached the vendor keeps its quota spend"
    assert events[0].cost_minor_units is None
    assert events[0].attempt_count == 1
    assert events[0].vendor_reported_usage is False, "an unanswered refusal books no invented counters"


def test_a_cancelled_dial_books_the_request_count_but_never_a_money_figure():
    """The same priced call freezes 14 minor units when answered and nothing when cancelled."""
    world = _metered_world("cancelbill")
    db = SessionLocal()
    try:
        assert record_call_usage(
            db,
            tenant_id=world["tenant_id"],
            task_id=None,
            reported_provider=world["vendor_id"],
            model_ref="metered-model",
            usage={"prompt_tokens": 6, "completion_tokens": 4, "total_tokens": 10},
            provider_attempts=[
                {"provider": world["vendor_id"], "outcome": "failed"},
                {"provider": world["vendor_id"], "outcome": "skipped"},
            ],
            duration_ms=5,
            billable=False,
        ) is True
        db.commit()
    finally:
        db.close()
    db = SessionLocal()
    try:
        row = db.query(UsageEvent).filter(UsageEvent.tenant_id == world["tenant_id"]).one()
    finally:
        db.close()
    assert row.cost_minor_units is None, "a cancelled call may not freeze a money figure"
    assert row.product_id == world["product_id"], "the attribution survives for reconciliation"
    assert (row.input_tokens, row.output_tokens, row.total_tokens) == (6, 4, 10)
    assert row.attempt_count == 1, "the skipped fallback is not booked as a second dial"

    control = _metered_world("cancelbill-billed")
    db = SessionLocal()
    try:
        assert _book(db, control) is True
        db.commit()
    finally:
        db.close()
    db = SessionLocal()
    try:
        billed = db.query(UsageEvent).filter(UsageEvent.tenant_id == control["tenant_id"]).one()
    finally:
        db.close()
    assert billed.cost_minor_units == 14, "the switch must not silence the price of an answered call"


def test_the_task_path_publishes_both_counter_families_and_the_type_headers():
    """No caller that books usage can skip the meter: the funnel is the only write path."""
    api_key = "usage-ledger-key-m5ctr1"
    agent_id = _seed_tenant_and_agent(api_key, "Counter Task Tenant")
    before = _usage_counters()
    response = _run_sync_task(
        api_key,
        agent_id,
        {
            "output": "[gpt-4o-mini] Hi",
            "model": "gpt-4o-mini",
            "usage": {"prompt_tokens": 2, "completion_tokens": 4, "total_tokens": 6},
            "provider": "platform",
        },
        "usage-counter-1",
    )
    assert response.status_code == 202
    assert response.json()["status"] == "succeeded"
    key = 'hermes_usage_tokens_total{product="unlisted",provider="platform"}'
    cost_key = 'hermes_usage_cost_minor_units_total{product="unlisted",provider="platform"}'
    after = _usage_counters()
    assert after[key] - before.get(key, 0.0) == 6.0
    assert after[cost_key] - before.get(cost_key, 0.0) == 0.0, "an unlisted call has no booked amount"
    body = client.get("/metrics", headers={"Authorization": "Bearer change-me"}).text
    assert "# TYPE hermes_usage_tokens_total counter" in body
    assert "# TYPE hermes_usage_cost_minor_units_total counter" in body


def test_an_unknown_spend_attempt_settles_the_row_instead_of_re_dialling(monkeypatch, caplog):
    """K1's worker-side half: an unknown outcome must not buy a second dial for one prompt.

    The attempt budget is three here, so a retry is genuinely available; what decides the branch is
    the spend class carried by the error. The control leg books a provably-unbilled failure on a
    second task and reads the opposite -- Celery is asked to retry and the row stays open -- so a
    green above cannot come from a worker that never retries anything.
    """
    import logging

    from celery.exceptions import Retry

    from app.config import settings
    from app.worker import execute_task_by_id as worker_execute

    api_key = "usage-spend-split-key-1"
    agent_id = _seed_tenant_and_agent(api_key, "Spend Split Tenant")
    monkeypatch.setattr(settings, "task_retry_limit", 3)

    def queue(idempotency: str) -> str:
        with patch("app.routes.tasks.execute_task_by_id.apply_async"):
            created = client.post(
                "/v1/tasks",
                headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": idempotency},
                json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "async"},
            )
        assert created.status_code == 202, created.text
        return created.json()["id"]

    def row(task_id: str) -> Task:
        db = SessionLocal()
        try:
            return db.query(Task).filter(Task.id == task_id).one()
        finally:
            db.close()

    # `self.retry()` publishes to a broker, which a direct call has no business doing: the recorder
    # replaces it so the assertion covers the branch the worker takes, not Celery's eager semantics.
    retries: list[str] = []

    def record_retry(*_args, **_kwargs):
        retries.append("scheduled")
        raise Retry("retry scheduled")

    monkeypatch.setattr(worker_execute, "retry", record_retry)
    caplog.set_level(logging.INFO, logger="hermes.audit")

    unknown_task = queue("spend-split-unknown")
    unknown_dials: list[str] = []

    def unknown_spend(**_kwargs):
        unknown_dials.append("dialed")
        raise ModelProviderError("upstream stalled after accepting the request", spend="unknown")

    with patch("app.providers.chat_completion", side_effect=unknown_spend):
        worker_execute(unknown_task)

    settled = row(unknown_task)
    assert unknown_dials == ["dialed"], "an unknown spend must not re-dial the same prompt"
    assert retries == [], "an unknown spend must not schedule a retry"
    assert settled.status == "failed", settled.error
    assert settled.completed_at is not None
    events = [getattr(record, "audit_event", "") for record in caplog.records]
    assert "task_retry_suppressed_unknown_spend" in events

    unbilled_task = queue("spend-split-unbilled")
    unbilled_dials: list[str] = []

    def unbilled(**_kwargs):
        unbilled_dials.append("dialed")
        raise ModelProviderError("upstream refused before serving", spend="no_spend")

    with patch("app.providers.chat_completion", side_effect=unbilled), pytest.raises(Retry):
        worker_execute(unbilled_task)

    assert unbilled_dials == ["dialed"], "one vendor call per task run"
    assert retries == ["scheduled"], "a provably unbilled failure takes the retry path"
    assert row(unbilled_task).status == "running", "the row stays open for the scheduled retry"
    events = [getattr(record, "audit_event", "") for record in caplog.records]
    assert events.count("task_retry_suppressed_unknown_spend") == 1, events
