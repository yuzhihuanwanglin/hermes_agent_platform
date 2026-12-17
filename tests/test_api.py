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
    with patch("app.execution.chat_completion", return_value=provider_result) as completion:
        task_response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer tenant-api-key-123456", "Idempotency-Key": "test-1"},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "mode": "sync"},
        )
    assert task_response.status_code == 202
    task = task_response.json()
    assert task["status"] == "succeeded"
    assert task["result"]["output"] == "[gpt-4o-mini] Hello"
    assert task["result"]["model_tier"] == "standard"
    assert "reasoning_effort" not in completion.call_args.kwargs["parameters"]

    repeated = client.post(
        "/v1/tasks",
        headers={"Authorization": "Bearer tenant-api-key-123456", "Idempotency-Key": "test-1"},
        json={"agent_id": agent_id, "input": {"prompt": "Ignored"}, "mode": "sync"},
    )
    assert repeated.json()["id"] == task["id"]


def test_task_list_supports_pagination_and_status_filter():
    tenant_key = "task-list-tenant-key-123456"
    tenant_response = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Task List Tenant", "api_key": tenant_key},
    )
    agent_response = client.post(
        "/v1/agents",
        headers={"Authorization": f"Bearer {tenant_key}"},
        json={"name": "Task List Agent"},
    )
    assert tenant_response.status_code == agent_response.status_code == 201
    agent_id = agent_response.json()["id"]
    with patch("app.routes.tasks.execute_task"):
        created = [
            client.post(
                "/v1/tasks",
                headers={"Authorization": f"Bearer {tenant_key}"},
                json={
                    "agent_id": agent_id,
                    "input": {"prompt": f"Task {index}"},
                    "mode": "sync",
                },
            )
            for index in range(2)
        ]
    assert all(response.status_code == 202 for response in created)

    first_page = client.get(
        "/v1/tasks?offset=0&limit=1&status=queued",
        headers={"Authorization": f"Bearer {tenant_key}"},
    )
    second_page = client.get(
        "/v1/tasks?offset=1&limit=1&status=queued",
        headers={"Authorization": f"Bearer {tenant_key}"},
    )
    no_matches = client.get(
        "/v1/tasks?status=succeeded",
        headers={"Authorization": f"Bearer {tenant_key}"},
    )

    assert first_page.status_code == second_page.status_code == no_matches.status_code == 200
    assert len(first_page.json()) == len(second_page.json()) == 1
    assert first_page.json()[0]["id"] != second_page.json()[0]["id"]
    assert no_matches.json() == []


def test_agent_can_select_provider_model_and_store_token_encrypted(monkeypatch):
    from cryptography.fernet import Fernet

    from app.config import settings
    from app.database import SessionLocal
    from app.models import Agent, Task

    monkeypatch.setattr(
        settings,
        "model_credential_encryption_key",
        Fernet.generate_key().decode("ascii"),
    )
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "BYOK Tenant", "api_key": "byok-tenant-api-key-123"},
    )
    agent_response = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer byok-tenant-api-key-123"},
        json={"name": "BYOK Agent", "memory_mode": "none"},
    )
    assert tenant.status_code == agent_response.status_code == 201
    agent_id = agent_response.json()["id"]
    token = "user-qwen-secret-token"

    configured = client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers={"Authorization": "Bearer byok-tenant-api-key-123"},
        json={"provider": "qwen", "model": "qwen-plus", "api_token": token},
    )
    assert configured.status_code == 200
    assert configured.json() == {
        "agent_id": agent_id,
        "provider": "qwen",
        "model": "qwen-plus",
        "model_tier": "auto",
        "api_token_configured": True,
    }
    assert token not in configured.text

    db = SessionLocal()
    try:
        agent = db.query(Agent).filter(Agent.id == agent_id).one()
        assert agent.model_api_key_encrypted != token
        assert agent.model_provider == "qwen"
    finally:
        db.close()

    settings_response = client.get(
        f"/v1/agents/{agent_id}/model-provider",
        headers={"Authorization": "Bearer byok-tenant-api-key-123"},
    )
    assert settings_response.json()["api_token_configured"] is True
    assert token not in settings_response.text
    options = client.get("/v1/agents/model-providers").json()["providers"]
    qwen_options = next(option for option in options if option["id"] == "qwen")
    assert "qwen-plus" in qwen_options["models"]

    with patch(
        "app.execution.chat_completion",
        return_value={
            "output": "Hello from Qwen",
            "model": "qwen-plus",
            "usage": {},
            "provider": "openai-compatible",
        },
    ) as completion:
        task = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer byok-tenant-api-key-123"},
            json={
                "agent_id": agent_id,
                "input": {"prompt": "Hello"},
                "route": "assistant",
            },
        )
    assert task.status_code == 202
    assert task.json()["status"] == "succeeded"
    credentials = completion.call_args.kwargs["credentials"]
    assert credentials.api_base == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert credentials.api_key == token
    db = SessionLocal()
    try:
        task_record = db.query(Task).filter(Task.id == task.json()["id"]).one()
        encrypted_snapshot_token = task_record.config_snapshot["model_api_key_encrypted"]
        assert encrypted_snapshot_token != token
    finally:
        db.close()

    other_tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Other BYOK Tenant", "api_key": "other-byok-tenant-key-123"},
    )
    assert other_tenant.status_code == 201
    cross_tenant = client.get(
        f"/v1/agents/{agent_id}/model-provider",
        headers={"Authorization": "Bearer other-byok-tenant-key-123"},
    )
    assert cross_tenant.status_code == 404


def test_stream_rejects_unsupported_manual_model_tier():
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Tier Tenant", "api_key": "tier-tenant-api-key-123"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer tier-tenant-api-key-123"},
        json={"name": "Tier Agent", "memory_mode": "none"},
    )
    assert tenant.status_code == agent.status_code == 201

    response = client.post(
        "/v1/tasks/stream",
        headers={"Authorization": "Bearer tier-tenant-api-key-123"},
        json={
            "agent_id": agent.json()["id"],
            "input": {"prompt": "Analyze this"},
            "route": "assistant",
            "model_tier": "high",
        },
    )

    assert response.status_code == 422
    assert "not known to support" in response.json()["detail"]


def test_agent_model_provider_requires_encryption_key_and_user_token(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "model_credential_encryption_key", None)
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Provider Setup Tenant", "api_key": "provider-setup-key-123"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer provider-setup-key-123"},
        json={"name": "Provider Setup Agent"},
    )
    headers = {"Authorization": "Bearer provider-setup-key-123"}
    agent_id = agent.json()["id"]

    missing_token = client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers=headers,
        json={"provider": "deepseek", "model": "deepseek-chat"},
    )
    assert missing_token.status_code == 422

    missing_encryption_key = client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers=headers,
        json={
            "provider": "deepseek",
            "model": "deepseek-chat",
            "api_token": "deepseek-secret-token",
        },
    )
    assert missing_encryption_key.status_code == 503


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


def test_coding_task_requires_registered_opencode_runtime(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Coding Tenant", "api_key": "coding-api-key-123456"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer coding-api-key-123456"},
        json={"name": "Coding Agent"},
    )
    assert agent.status_code == 201

    response = client.post(
        "/v1/tasks",
        headers={"Authorization": "Bearer coding-api-key-123456"},
        json={
            "agent_id": agent.json()["id"],
            "input": {"prompt": "Fix the bug in app/routes/tasks.py"},
        },
    )
    assert response.status_code == 409
    assert "OpenCode runtime" in response.json()["detail"]


def test_admin_can_assign_isolated_opencode_runtime(monkeypatch, tmp_path):
    from app.config import settings

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "opencode")
    (tmp_path / "agent-one").mkdir()

    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Runtime Tenant", "api_key": "runtime-api-key-123456"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer runtime-api-key-123456"},
        json={"name": "Runtime Agent"},
    )
    agent_id = agent.json()["id"]

    response = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "agent-one", "opencode_url": "http://opencode:4096"},
    )
    assert response.status_code == 200
    assert response.json()["workspace_path"] == "agent-one"
    assert response.json()["coding_enabled"] is True
    with patch("app.routes.admin.opencode_runtime_health"):
        health = client.get(
            f"/v1/admin/agents/{agent_id}/coding-runtime",
            headers={"Authorization": "Bearer change-me"},
        )
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    admin_agents = client.get(
        "/v1/admin/agents",
        headers={"Authorization": "Bearer change-me"},
    )
    assert any(item["id"] == agent_id for item in admin_agents.json())

    from app.database import SessionLocal
    from app.models import Task

    db = SessionLocal()
    db.add(Task(
        tenant_id=tenant.json()["id"],
        agent_id=agent_id,
        status="queued",
        mode="async",
        input={"prompt": "Queued coding task"},
    ))
    db.commit()
    db.close()

    blocked_reconfigure = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "agent-one", "opencode_url": "http://opencode:4097"},
    )
    assert blocked_reconfigure.status_code == 409
    blocked_remove = client.delete(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
    )
    assert blocked_remove.status_code == 409

    invalid_path = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "../outside", "opencode_url": "http://opencode:4096"},
    )
    assert invalid_path.status_code == 400

    invalid_host = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "agent-one", "opencode_url": "http://127.0.0.1:4096"},
    )
    assert invalid_host.status_code == 400


def test_admin_overview_reports_runtime_capacity_alert(monkeypatch, tmp_path):
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Task

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "capacity-opencode")
    monkeypatch.setattr(settings, "opencode_runtime_concurrency_limit", 2)
    (tmp_path / "capacity-agent").mkdir()
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Capacity Tenant", "api_key": "capacity-task-key-123"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer capacity-task-key-123"},
        json={"name": "Capacity Agent"},
    )
    agent_id = agent.json()["id"]
    configured = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={
            "workspace_path": "capacity-agent",
            "opencode_url": "http://capacity-opencode:4096",
        },
    )
    assert configured.status_code == 200

    db = SessionLocal()
    try:
        db.add_all(
            [
                Task(
                    tenant_id=tenant.json()["id"],
                    agent_id=agent_id,
                    status="running",
                    mode="async",
                )
                for _ in range(2)
            ]
        )
        db.commit()
    finally:
        db.close()

    response = client.get(
        "/v1/admin/overview",
        headers={"Authorization": "Bearer change-me"},
    )
    assert response.status_code == 200
    assert response.json()["capacity_alerts"] == [
        {
            "agent_id": agent_id,
            "agent_name": "Capacity Agent",
            "active_tasks": 2,
            "limit": 2,
            "severity": "critical",
        }
    ]


def test_coding_task_is_queued_for_opencode(monkeypatch, tmp_path):
    from app.config import settings

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "opencode-two")
    (tmp_path / "agent-two").mkdir()

    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Coding Queue Tenant", "api_key": "coding-queue-key-123456"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer coding-queue-key-123456"},
        json={"name": "Coding Queue Agent"},
    )
    assert agent.status_code == 201
    agent_id = agent.json()["id"]
    configured = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "agent-two", "opencode_url": "http://opencode-two:4096"},
    )
    assert configured.status_code == 200

    with patch("app.routes.tasks.execute_task_by_id.apply_async") as apply_async:
        response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer coding-queue-key-123456"},
            json={
                "agent_id": agent_id,
                "input": {"prompt": "Fix the bug in app/routes/tasks.py"},
                "mode": "sync",
            },
        )

    assert response.status_code == 202
    assert response.json()["mode"] == "async"
    assert response.json()["status"] == "queued"
    apply_async.assert_called_once()


def test_mixed_auto_route_runs_assistant_and_coding_subtasks(monkeypatch, tmp_path):
    from app.config import settings
    from app.database import SessionLocal
    from app.execution import execute_task
    from app.models import Agent, Task

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "hybrid-opencode")
    (tmp_path / "hybrid-agent").mkdir()

    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Hybrid Tenant", "api_key": "hybrid-task-key-123456"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer hybrid-task-key-123456"},
        json={"name": "Hybrid Agent", "memory_mode": "none"},
    )
    assert tenant.status_code == agent.status_code == 201
    agent_id = agent.json()["id"]
    configured = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "hybrid-agent", "opencode_url": "http://hybrid-opencode:4096"},
    )
    assert configured.status_code == 200

    with patch("app.routes.tasks.execute_task_by_id.apply_async") as apply_async:
        response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer hybrid-task-key-123456"},
            json={
                "agent_id": agent_id,
                "input": {
                    "prompt": (
                        "Explain HTTP caching, add a cache header to app.py, "
                        "explain the change, add a regression test to tests/test_tasks.py, "
                        "and summarize the work"
                    )
                },
                "route": "auto",
            },
        )
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    apply_async.assert_called_once()

    db = SessionLocal()
    try:
        task = db.query(Task).filter(Task.id == response.json()["id"]).one()
        stored_agent = db.query(Agent).filter(Agent.id == agent_id).one()
        assert task.config_snapshot["execution_backend"] == "hybrid"
        assert [step["route"] for step in task.config_snapshot["execution_plan"]] == [
            "assistant",
            "coding",
            "assistant",
            "coding",
            "assistant",
        ]

        coding_outputs = iter(["Header added", "Regression test added"])
        coding_changes = iter(["app.py", "tests/test_tasks.py"])

        def fake_coding_completion(**kwargs):
            output = next(coding_outputs)
            changed_file = next(coding_changes)
            kwargs["on_text_delta"](output)
            return {
                "output": output,
                "model": "openai/gpt-4.1",
                "usage": {},
                "provider": "opencode",
                "changes": [{"file": changed_file, "status": "modified"}],
                "warnings": [],
            }

        with patch(
            "app.execution.chat_completion",
            side_effect=[
                {
                    "output": "Caching explained",
                    "model": "assistant-model",
                    "usage": {},
                    "provider": "assistant",
                },
                {
                    "output": "The change adds a cache header.",
                    "model": "assistant-model",
                    "usage": {},
                    "provider": "assistant",
                },
                {
                    "output": "The header and regression test are complete.",
                    "model": "assistant-model",
                    "usage": {},
                    "provider": "assistant",
                },
            ],
        ) as assistant_completion, patch(
            "app.execution.opencode_completion",
            side_effect=fake_coding_completion,
        ) as coding_completion:
            assert execute_task(db, task, stored_agent) is True
        db.refresh(task)
        assert task.status == "succeeded"
        assert task.result["output"] == (
            "Assistant response:\nCaching explained\n\n"
            "Coding result:\nHeader added\n\n"
            "Assistant response:\nThe change adds a cache header.\n\n"
            "Coding result:\nRegression test added\n\n"
            "Assistant response:\nThe header and regression test are complete."
        )
        assert task.result["changes"] == [
            {"file": "app.py", "status": "modified"},
            {"file": "tests/test_tasks.py", "status": "modified"},
        ]
        assert task.result["metrics"]["attempt"] == 1
        assert task.result["metrics"]["duration_ms"] >= 0
        assert assistant_completion.call_count == 3
        assert "Coding result:\nHeader added" in assistant_completion.call_args_list[1].kwargs["prompt"]
        assert "Coding result:\nRegression test added" in assistant_completion.call_args_list[2].kwargs["prompt"]
        coding_task_ids = [
            call.kwargs["task_id"] for call in coding_completion.call_args_list
        ]
        assert len(set(coding_task_ids)) == 2
    finally:
        db.close()


def test_coding_task_can_be_cancelled_in_opencode(monkeypatch, tmp_path):
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Task

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "cancel-opencode")
    (tmp_path / "cancel-agent").mkdir()

    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Cancel Tenant", "api_key": "cancel-task-key-123456"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer cancel-task-key-123456"},
        json={"name": "Cancel Agent"},
    )
    assert tenant.status_code == agent.status_code == 201
    agent_id = agent.json()["id"]
    configured = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "cancel-agent", "opencode_url": "http://cancel-opencode:4096"},
    )
    assert configured.status_code == 200

    db = SessionLocal()
    task = Task(
        tenant_id=tenant.json()["id"],
        agent_id=agent_id,
        status="running",
        mode="async",
        input={"session_id": "cancel-session"},
        config_snapshot={
            "execution_backend": "opencode",
            "opencode_base_url": "http://cancel-opencode:4096",
        },
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    task_id = task.id
    db.close()

    with patch("app.routes.tasks.opencode_interrupt", return_value=True) as interrupt:
        response = client.post(
            f"/v1/tasks/{task_id}/cancel",
            headers={"Authorization": "Bearer cancel-task-key-123456"},
        )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    interrupt.assert_called_once()


def test_coding_stream_tracks_durable_task_and_emits_result(monkeypatch, tmp_path):
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Task

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", "stream-opencode")
    (tmp_path / "stream-agent").mkdir()
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Stream Tenant", "api_key": "stream-task-key-123456"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer stream-task-key-123456"},
        json={"name": "Stream Agent"},
    )
    assert tenant.status_code == agent.status_code == 201
    agent_id = agent.json()["id"]
    configured = client.patch(
        f"/v1/admin/agents/{agent_id}/coding-runtime",
        headers={"Authorization": "Bearer change-me"},
        json={"workspace_path": "stream-agent", "opencode_url": "http://stream-opencode:4096"},
    )
    assert configured.status_code == 200

    states = iter(
        [
            {
                "status": "running",
                "progress": 30,
                "result": {"partial_output": "Streamed ", "streaming": True},
                "error": None,
            },
            {
                "status": "succeeded",
                "progress": 100,
                "result": {
                    "output": "Streamed coding result",
                    "changes": [{"file": "src/main.py", "status": "modified"}],
                },
                "error": None,
            },
        ]
    )

    def read_task_state(task_id, tenant_id):
        state = next(states)
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == task_id).one()
            task.status = state["status"]
            task.progress = state["progress"]
            task.result = state["result"]
            db.commit()
        finally:
            db.close()
        return state

    with patch("app.routes.tasks.execute_task_by_id.apply_async"), patch(
        "app.routes.tasks._read_task_state", side_effect=read_task_state
    ):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": "Bearer stream-task-key-123456"},
            json={
                "agent_id": agent_id,
                "input": {"prompt": "Fix the bug in app/main.py"},
                "route": "coding",
            },
        )

    assert response.status_code == 200
    assert "event: task" in response.text
    assert "Streamed coding result" in response.text
    assert 'event: token\ndata: "Streamed "' in response.text
    assert 'event: token\ndata: "coding result"' in response.text
    assert '"file": "src/main.py"' in response.text
    assert "data: [DONE]" in response.text


def test_task_route_can_explicitly_choose_hermes_for_code_like_prompt():
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Route Override", "api_key": "route-override-key-123"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer route-override-key-123"},
        json={"name": "Route Override Agent"},
    )
    assert tenant.status_code == agent.status_code == 201
    result = {
        "output": "Hermes handled this request",
        "model": "gpt-4o-mini",
        "usage": {},
        "provider": "openai-compatible",
    }

    with patch("app.execution.chat_completion", return_value=result):
        response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer route-override-key-123"},
            json={
                "agent_id": agent.json()["id"],
                "input": {"prompt": "Fix the bug in app/main.py"},
                "route": "assistant",
            },
        )

    assert response.status_code == 202
    assert response.json()["status"] == "succeeded"
    assert response.json()["result"]["execution_backend"] == "hermes"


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


def test_memory_search_pagination_retention_and_clear(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "memory_max_long_term_entries", 2)
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Memory Lifecycle", "api_key": "memory-lifecycle-key-123"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer memory-lifecycle-key-123"},
        json={"name": "Memory Lifecycle Agent", "memory_mode": "long_term"},
    )
    agent_id = agent.json()["id"]

    first_memory_id = None
    for content in (
        "First distinct preference",
        "First distinct preference",
        "Second distinct preference",
        "Third distinct preference",
    ):
        response = client.post(
            "/v1/memory",
            headers={"Authorization": "Bearer memory-lifecycle-key-123"},
            json={"agent_id": agent_id, "content": content},
        )
        assert response.status_code == 200
        if first_memory_id is None:
            first_memory_id = response.json()["id"]
        elif content == "First distinct preference":
            assert response.json()["id"] == first_memory_id

    page = client.get(
        f"/v1/memory?agent_id={agent_id}&q=Second&offset=0&limit=1",
        headers={"Authorization": "Bearer memory-lifecycle-key-123"},
    )
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert page.json()["data"][0]["content"] == "Second distinct preference"
    assert page.json()["search_type"] == "text"

    first_page = client.get(
        f"/v1/memory?agent_id={agent_id}&offset=0&limit=1",
        headers={"Authorization": "Bearer memory-lifecycle-key-123"},
    )
    second_page = client.get(
        f"/v1/memory?agent_id={agent_id}&offset=1&limit=1",
        headers={"Authorization": "Bearer memory-lifecycle-key-123"},
    )
    assert first_page.json()["total"] == 2
    assert len(first_page.json()["data"]) == len(second_page.json()["data"]) == 1
    assert first_page.json()["data"][0]["id"] != second_page.json()["data"][0]["id"]

    stats = client.get(
        f"/v1/memory/stats?agent_id={agent_id}",
        headers={"Authorization": "Bearer memory-lifecycle-key-123"},
    )
    assert stats.json()["long_term_entries"] == 2
    assert stats.json()["long_term_limit"] == 2

    cleared = client.delete(
        f"/v1/memory/clear?agent_id={agent_id}&scope=long_term",
        headers={"Authorization": "Bearer memory-lifecycle-key-123"},
    )
    assert cleared.status_code == 200
    assert cleared.json()["deleted_entries"] == 2


def test_expired_long_term_memory_is_removed_on_access():
    from datetime import datetime, timedelta, timezone

    from app.database import SessionLocal
    from app.models import MemoryEntry

    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Memory Expiry", "api_key": "memory-expiry-key-123"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer memory-expiry-key-123"},
        json={"name": "Expiry Agent"},
    )
    agent_id = agent.json()["id"]
    created = client.post(
        "/v1/memory",
        headers={"Authorization": "Bearer memory-expiry-key-123"},
        json={"agent_id": agent_id, "content": "Expired fact"},
    )
    db = SessionLocal()
    try:
        entry = db.query(MemoryEntry).filter(
            MemoryEntry.id == created.json()["id"]
        ).one()
        entry.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
        db.commit()
    finally:
        db.close()

    response = client.get(
        f"/v1/memory?agent_id={agent_id}",
        headers={"Authorization": "Bearer memory-expiry-key-123"},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 0


def test_session_memory_can_be_deleted():
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Session Cleanup", "api_key": "session-cleanup-key-123"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer session-cleanup-key-123"},
        json={"name": "Session Cleanup Agent"},
    )
    agent_id = agent.json()["id"]
    created = client.post(
        "/v1/memory",
        headers={"Authorization": "Bearer session-cleanup-key-123"},
        json={
            "agent_id": agent_id,
            "content": "Temporary session fact",
            "scope": "session",
            "session_id": "cleanup-session",
        },
    )
    assert created.status_code == 200

    deleted = client.delete(
        f"/v1/memory/sessions/cleanup-session?agent_id={agent_id}",
        headers={"Authorization": "Bearer session-cleanup-key-123"},
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted_entries"] == 1
    listed = client.get(
        f"/v1/memory?agent_id={agent_id}&scope=session",
        headers={"Authorization": "Bearer session-cleanup-key-123"},
    )
    assert listed.json()["total"] == 0


def test_long_term_memory_is_extracted_after_task():
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Memory Extraction", "api_key": "memory-extraction-key-123"},
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer memory-extraction-key-123"},
        json={"name": "Extraction Agent", "memory_mode": "long_term"},
    )
    agent_id = agent.json()["id"]
    task_result = {
        "output": "I will keep that in mind.",
        "model": "gpt-4o-mini",
        "usage": {},
        "provider": "openai-compatible",
    }
    extraction_result = {"output": '{"memories":["The user prefers concise answers"]}'}
    with patch("app.execution.chat_completion", return_value=task_result), patch(
        "app.memory.chat_completion", return_value=extraction_result
    ), patch("app.memory._create_embedding", return_value=None):
        response = client.post(
            "/v1/tasks",
            headers={"Authorization": "Bearer memory-extraction-key-123"},
            json={
                "agent_id": agent_id,
                "input": {"prompt": "Please keep answers short"},
                "mode": "sync",
            },
        )
    assert response.json()["status"] == "succeeded"
    memories = client.get(
        f"/v1/memory?agent_id={agent_id}&scope=long_term",
        headers={"Authorization": "Bearer memory-extraction-key-123"},
    )
    assert memories.json()["total"] == 1
    assert memories.json()["data"][0]["content"] == "The user prefers concise answers"


def test_session_memory_is_summarized_and_rotated():
    from app.database import SessionLocal
    from app.memory import compact_session_memory
    from app.models import MemoryEntry, MemorySession

    db = SessionLocal()
    session = MemorySession(
        tenant_id="summary-test-tenant",
        agent_id="summary-test-agent",
        external_session_id="summary-test-session",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    db.add_all([
        MemoryEntry(
            tenant_id=session.tenant_id,
            agent_id=session.agent_id,
            memory_session_id=session.id,
            scope="session",
            role="user" if index % 2 == 0 else "assistant",
            content=f"Conversation message {index}",
        )
        for index in range(42)
    ])
    db.commit()

    try:
        with patch(
            "app.memory.chat_completion",
            return_value={"output": "Important preference summary"},
        ):
            compact_session_memory(db, session, "test-model")
        remaining = db.query(MemoryEntry).filter(
            MemoryEntry.memory_session_id == session.id
        ).count()
        db.refresh(session)
        assert remaining == 20
        assert session.summary == "Important preference summary"
    finally:
        db.query(MemoryEntry).filter(
            MemoryEntry.memory_session_id == session.id
        ).delete(synchronize_session=False)
        db.delete(session)
        db.commit()
        db.close()
