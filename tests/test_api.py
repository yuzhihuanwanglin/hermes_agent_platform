from fastapi.testclient import TestClient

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
