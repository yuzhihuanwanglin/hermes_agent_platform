from fastapi.testclient import TestClient
from unittest.mock import patch

from app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_tenant_agent_and_sync_task():
    tenant_response = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Test Tenant", "api_key": "tenant-api-key-123456", "concurrency_limit": 10},
    )
    assert tenant_response.status_code == 201

    agent_response = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer tenant-api-key-123456"},
        json={"name": "Support", "system_prompt": "Help users", "model": "gpt-4o-mini"},
    )
    assert agent_response.status_code == 201
    agent_id = agent_response.json()["id"]

    provider_result = {
        "output": "[gpt-4o-mini] Hello",
        "model": "gpt-4o-mini",
        "usage": {"prompt_tokens": 2, "completion_tokens": 4, "total_tokens": 6},
        "provider": "openai-compatible",
    }
    with patch("app.execution.chat_completion", return_value=provider_result):
        task_response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer tenant-api-key-123456", "Idempotency-Key": "test-1"},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "sync"},
        )
    assert task_response.status_code == 202
    task = task_response.json()
    assert task["status"] == "succeeded"
    assert task["result"]["output"] == "[gpt-4o-mini] Hello"

    repeated = client.post(
        "/v1/tasks",
        headers={"Authorization": "Bearer tenant-api-key-123456", "Idempotency-Key": "test-1"},
        json={"agent_id": agent_id, "input": {"prompt": "Ignored"}, "mode": "sync"},
    )
    assert repeated.json()["id"] == task["id"]


def test_async_task_is_queued_for_worker():
    tenant_response = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Async Tenant", "api_key": "async-api-key-123456", "concurrency_limit": 10},
    )
    assert tenant_response.status_code == 201

    agent_response = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer async-api-key-123456"},
        json={"name": "Async Support", "model": "gpt-4o-mini"},
    )
    assert agent_response.status_code == 201

    with patch("app.routes.tasks.execute_task_by_id.delay") as delay:
        task_response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer async-api-key-123456"},
            json={"agent_id": agent_response.json()["id"], "input": {"prompt": "Async"}, "mode": "async"},
        )

    assert task_response.status_code == 202
    assert task_response.json()["status"] == "queued"
    delay.assert_called_once_with(task_response.json()["id"])
