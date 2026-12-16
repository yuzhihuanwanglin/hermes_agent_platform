from fastapi.testclient import TestClient
from unittest.mock import patch
from io import BytesIO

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

    with patch("app.routes.tasks.execute_task_by_id.apply_async") as apply_async:
        task_response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer async-api-key-123456"},
            json={"agent_id": agent_response.json()["id"], "input": {"prompt": "Async"}, "mode": "async"},
        )

    assert task_response.status_code == 202
    assert task_response.json()["status"] == "queued"
    apply_async.assert_called_once()
    assert apply_async.call_args.kwargs["args"] == (task_response.json()["id"],)


def test_tenant_cannot_access_another_tenant_agent():
    first = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "First", "api_key": "first-api-key-123456"},
    )
    second = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Second", "api_key": "second-api-key-123456"},
    )
    assert first.status_code == 201
    assert second.status_code == 201

    first_agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer first-api-key-123456"},
        json={"name": "Private", "model": "gpt-4o-mini"},
    )
    agent_id = first_agent.json()["id"]

    response = client.get(
        f"/v1/agents/{agent_id}",
        headers={"Authorization": "Bearer second-api-key-123456"},
    )
    assert response.status_code == 404


def test_tenant_concurrency_limit_is_enforced():
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Limited", "api_key": "limited-api-key-123456", "concurrency_limit": 1},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer limited-api-key-123456"},
        json={"name": "Limited Agent", "model": "gpt-4o-mini"},
    )
    assert agent.status_code == 201

    from app.database import SessionLocal
    from app.models import Task
    db = SessionLocal()
    db.add(Task(
        tenant_id=tenant.json()["id"],
        agent_id=agent.json()["id"],
        status="running",
        mode="async",
        input={"prompt": "Existing"},
    ))
    db.commit()
    db.close()

    response = client.post(
        "/v1/tasks",
        headers={"Authorization": "Bearer limited-api-key-123456"},
        json={"agent_id": agent.json()["id"], "input": {"prompt": "Blocked"}, "mode": "async"},
    )
    assert response.status_code == 429


def test_file_upload_download_and_tenant_isolation(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "file_storage_root", str(tmp_path))

    first = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "File First", "api_key": "file-first-api-key-123"},
    )
    second = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "File Second", "api_key": "file-second-api-key-123"},
    )
    assert first.status_code == 201
    assert second.status_code == 201

    upload = client.post(
        "/v1/files",
        headers={"Authorization": "Bearer file-first-api-key-123"},
        files={"upload": ("notes.txt", BytesIO(b"tenant private content"), "text/plain")},
    )
    assert upload.status_code == 200
    file_id = upload.json()["id"]

    download = client.get(
        f"/v1/files/{file_id}",
        headers={"Authorization": "Bearer file-first-api-key-123"},
    )
    assert download.status_code == 200
    assert download.content == b"tenant private content"

    forbidden = client.get(
        f"/v1/files/{file_id}",
        headers={"Authorization": "Bearer file-second-api-key-123"},
    )
    assert forbidden.status_code == 404


def test_invalid_memory_mode_is_rejected():
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Memory Validation", "api_key": "memory-validation-key-123"},
    )
    assert tenant.status_code == 201

    response = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer memory-validation-key-123"},
        json={
            "name": "Invalid Memory Agent",
            "model": "gpt-4o-mini",
            "memory_mode": "invalid",
        },
    )
    assert response.status_code == 422


def test_long_term_memory_is_tenant_isolated():
    first = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Memory First", "api_key": "memory-first-api-key-123"},
    )
    second = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Memory Second", "api_key": "memory-second-api-key-123"},
    )
    assert first.status_code == 201
    assert second.status_code == 201

    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer memory-first-api-key-123"},
        json={
            "name": "Memory Agent",
            "model": "gpt-4o-mini",
            "memory_mode": "long_term",
        },
    )
    assert agent.status_code == 201

    created = client.post(
        "/v1/memory",
        headers={"Authorization": "Bearer memory-first-api-key-123"},
        json={
            "agent_id": agent.json()["id"],
            "content": "The customer prefers concise answers",
            "scope": "long_term",
        },
    )
    assert created.status_code == 200

    own = client.get(
        f"/v1/memory?agent_id={agent.json()['id']}",
        headers={"Authorization": "Bearer memory-first-api-key-123"},
    )
    assert own.status_code == 200
    assert len(own.json()["data"]) == 1

    foreign = client.get(
        f"/v1/memory?agent_id={agent.json()['id']}",
        headers={"Authorization": "Bearer memory-second-api-key-123"},
    )
    assert foreign.status_code == 200
    assert foreign.json()["data"] == []
