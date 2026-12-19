"""Usage ledger tests: the write path books one row per billed call, and never breaks a task."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import UsageEvent
from app.usage import answering_provider, attempted_vendor_calls, normalize_usage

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
