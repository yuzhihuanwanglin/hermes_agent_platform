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
    with patch("app.providers.chat_completion", return_value=provider_result) as completion:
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
        "model_ref": "qwen/qwen-plus",
        "model_tier": "auto",
        # Two different tokens: the Agent's own is set, the vendor row's is not.
        "api_token_configured": True,
        "provider_token_configured": False,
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
    options = client.get(
        "/v1/agents/model-providers",
        headers={"Authorization": "Bearer byok-tenant-api-key-123"},
    ).json()["providers"]
    qwen_options = next(option for option in options if option["id"] == "qwen")
    assert "qwen-plus" in qwen_options["models"]

    with patch(
        "app.providers.chat_completion",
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
            "app.providers.chat_completion",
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

    with patch("app.providers.chat_completion", return_value=result):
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
    with patch("app.providers.chat_completion", return_value=task_result), patch(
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
    from app.models import Agent, MemoryEntry, MemorySession, Tenant

    db = SessionLocal()
    # memory_sessions points at tenants and agents with real foreign keys, which only PostgreSQL
    # enforces, so the parent rows have to exist before the session row does
    db.add(Tenant(id="summary-test-tenant", name="summary test tenant", api_key="summary-test-key"))
    db.flush()
    db.add(
        Agent(id="summary-test-agent", tenant_id="summary-test-tenant", name="summary test agent")
    )
    db.commit()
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
        db.query(Agent).filter(Agent.id == "summary-test-agent").delete(synchronize_session=False)
        db.query(Tenant).filter(Tenant.id == "summary-test-tenant").delete(synchronize_session=False)
        db.commit()
        db.close()


def test_stream_surfaces_truncation_as_error_without_done_sentinel(monkeypatch):
    from app.config import settings
    from app.providers import ModelProviderError

    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Truncated Stream Tenant", "api_key": "truncated-stream-key-123"},
    )
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": "Bearer truncated-stream-key-123"},
        json={"name": "Truncated Stream Agent", "memory_mode": "none"},
    )
    assert tenant.status_code == agent.status_code == 201

    async def truncated_stream(**_kwargs):
        yield "half an answer"
        raise ModelProviderError(
            "Model provider stream closed before the [DONE] sentinel; the response was truncated"
        )

    with patch("app.providers.chat_completion_stream", truncated_stream):
        response = client.post(
            "/v1/tasks/stream",
            headers={"Authorization": "Bearer truncated-stream-key-123"},
            json={
                "agent_id": agent.json()["id"],
                "input": {"prompt": "Say something"},
                "route": "assistant",
                "model_tier": "standard",
            },
        )

    assert response.status_code == 200
    assert "data: half an answer" in response.text
    assert "event: error" in response.text
    assert "truncated" in response.text
    assert "data: [DONE]" not in response.text


# --------------------------------------------------------------------------- #
# Hermes Provider registry over HTTP plus its task-level consequences: the row is
# the only source of endpoint/token/chain, deletion is refused while anything
# still points at it, and the task result names the vendor that actually answered.
# --------------------------------------------------------------------------- #

ADMIN_HEADER = {"Authorization": "Bearer change-me"}
REG = "aptest"


def _use_encryption(monkeypatch):
    from cryptography.fernet import Fernet

    from app.config import settings

    monkeypatch.setattr(
        settings, "model_credential_encryption_key", Fernet.generate_key().decode("ascii")
    )


def _register_vendor(provider_id, **payload):
    """Create a registry row, clearing a row an aborted run may have left behind."""
    client.delete(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN_HEADER)
    body = {
        "id": provider_id,
        "name": provider_id,
        "base_url": f"http://vendor.invalid:9/{provider_id}/v1",
        "models": ["m1"],
        "api_token": f"{provider_id}-token",
    }
    body.update(payload)
    return client.post("/v1/admin/model-providers", headers=ADMIN_HEADER, json=body)


def _vendor_agent(name, api_key, provider_id, model="m1"):
    tenant = client.post(
        "/v1/admin/tenants", headers=ADMIN_HEADER, json={"name": name, "api_key": api_key}
    )
    assert tenant.status_code == 201
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"name": f"{name} Agent", "memory_mode": "none", "model": f"{provider_id}/{model}"},
    )
    assert agent.status_code == 201, agent.text
    return api_key, agent.json()["id"]


def _vendor_answer(model, text):
    import httpx

    return httpx.Response(
        200,
        json={"model": model, "choices": [{"message": {"content": text}}], "usage": {"total_tokens": 2}},
        request=httpx.Request("POST", "http://vendor.invalid:9/v1/chat/completions"),
    )


def test_vendor_registry_crud_round_trip(monkeypatch):
    _use_encryption(monkeypatch)
    provider_id = f"{REG}_cr"
    created = _register_vendor(
        provider_id,
        models=["m1", "m2"],
        capabilities=["chat"],
        default_model="m2",
        fallback_providers=["qwen"],
        runtime_provider_ref="oc-cr",
    )
    assert created.status_code == 201, created.text
    assert created.json() == {
        "id": provider_id,
        "name": provider_id,
        "base_url": f"http://vendor.invalid:9/{provider_id}/v1",
        "protocol": "openai-chat-completions",
        "api_token_configured": True,
        "models": ["m1", "m2"],
        "capabilities": ["chat"],
        "reasoning_model_pattern": None,
        "default_model": "m2",
        "fallback_providers": ["qwen"],
        "runtime_provider_ref": "oc-cr",
        "enabled": True,
        "builtin": False,
    }
    assert f"{provider_id}-token" not in created.text

    listed = client.get("/v1/admin/model-providers", headers=ADMIN_HEADER).json()
    assert [row for row in listed if row["id"] == provider_id] == [created.json()]

    patched = client.patch(
        f"/v1/admin/model-providers/{provider_id}",
        headers=ADMIN_HEADER,
        json={
            "name": "Renamed vendor",
            "models": ["m3"],
            "fallback_providers": [],
            "runtime_provider_ref": None,
            "clear_api_token": True,
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Renamed vendor"
    assert patched.json()["models"] == ["m3"]
    assert patched.json()["fallback_providers"] == []
    assert patched.json()["runtime_provider_ref"] is None
    assert patched.json()["api_token_configured"] is False

    assert client.delete(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN_HEADER).status_code == 204
    assert client.get(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN_HEADER).status_code == 404


def test_vendor_registry_writes_require_the_admin_key():
    anonymous = client.get("/v1/admin/model-providers")
    wrong = client.get("/v1/admin/model-providers", headers={"Authorization": "Bearer not-the-admin-key"})
    assert (anonymous.status_code, wrong.status_code) == (401, 401)
    refused = client.post(
        "/v1/admin/model-providers",
        headers={"Authorization": "Bearer not-the-admin-key"},
        json={"id": f"{REG}_anon", "base_url": "http://vendor.invalid:9/v1"},
    )
    assert refused.status_code == 401
    assert client.get(f"/v1/admin/model-providers/{REG}_anon", headers=ADMIN_HEADER).status_code == 404


def test_vendor_registry_rejects_ids_protocols_endpoints_and_fallbacks():
    duplicate = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": "openai", "base_url": "https://api.openai.com/v1"},
    )
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"]

    protocol = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_proto", "base_url": "http://vendor.invalid:9/v1", "protocol": "gemini-generate-content"},
    )
    assert protocol.status_code == 422
    assert "no registered adapter" in protocol.json()["detail"]

    # The rejection above only means anything while the adapter registry is the single source of
    # "supported". Read the same registry back so a third adapter cannot be refused by accident;
    # both names are written literally here instead of imported from the product module.
    listed = client.get("/v1/admin/model-providers/protocols", headers=ADMIN_HEADER).json()["protocols"]
    assert sorted(listed) == ["anthropic-messages", "openai-chat-completions"]

    scheme = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_scheme", "base_url": "ftp://models.example/v1"},
    )
    assert scheme.status_code == 422
    assert "not http or https" in scheme.json()["detail"]

    credentials_in_url = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_creds", "base_url": "https://user:secret@models.example/v1"},
    )
    assert credentials_in_url.status_code == 422
    assert "must not embed credentials" in credentials_in_url.json()["detail"]

    self_fallback = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_self", "base_url": "http://vendor.invalid:9/v1", "fallback_providers": [f"{REG}_self"]},
    )
    assert self_fallback.status_code == 422
    assert "must not contain the provider itself" in self_fallback.json()["detail"]

    ghost_fallback = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_ghostfb", "base_url": "http://vendor.invalid:9/v1", "fallback_providers": [f"{REG}_nobody"]},
    )
    assert ghost_fallback.status_code == 422
    assert "is not a row in model_providers" in ghost_fallback.json()["detail"]

    bad_regex = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_regex", "base_url": "http://vendor.invalid:9/v1", "reasoning_model_pattern": "(unclosed"},
    )
    assert bad_regex.status_code == 422
    assert "not a valid regex" in bad_regex.json()["detail"]

    for leftover in (f"{REG}_self", f"{REG}_ghostfb", f"{REG}_regex"):
        client.delete(f"/v1/admin/model-providers/{leftover}", headers=ADMIN_HEADER)


def test_protocol_catalog_follows_the_adapter_registry(monkeypatch):
    from app import providers

    baseline = client.get("/v1/admin/model-providers/protocols", headers=ADMIN_HEADER).json()
    assert baseline["default"] == providers.DEFAULT_PROTOCOL
    assert providers.DEFAULT_PROTOCOL in baseline["protocols"]

    # A second adapter must show up without the endpoint being rewritten: this is what
    # proves the catalog is read from the registry instead of a hardcoded list.
    class _ScratchAdapter:
        protocol = "aptest-scratch-protocol"

        def complete(self, *args, **kwargs):
            raise NotImplementedError

    monkeypatch.setitem(providers._ADAPTERS, _ScratchAdapter.protocol, _ScratchAdapter())
    after = client.get("/v1/admin/model-providers/protocols", headers=ADMIN_HEADER).json()
    assert after["protocols"] == sorted([*baseline["protocols"], _ScratchAdapter.protocol])
    assert after["default"] == baseline["default"]

    # And a protocol with no adapter is refused at the write edge, not stored for later.
    refused = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN_HEADER,
        json={"id": f"{REG}_nolisting", "base_url": "http://vendor.invalid:9/v1", "protocol": "aptest-unlisted"},
    )
    assert refused.status_code == 422
    assert "aptest-unlisted" in refused.json()["detail"]
    assert _ScratchAdapter.protocol in refused.json()["detail"]


def test_builtin_vendor_is_disabled_not_deleted_and_the_platform_row_keeps_one_token_rule():
    refused = client.delete("/v1/admin/model-providers/openai", headers=ADMIN_HEADER)
    assert refused.status_code == 409
    assert "built in" in refused.json()["detail"]

    clear = client.patch(
        "/v1/admin/model-providers/platform", headers=ADMIN_HEADER, json={"clear_api_token": True}
    )
    assert clear.status_code == 422
    assert "OPENAI_API_KEY" in clear.json()["detail"]


def test_vendor_in_use_cannot_be_deleted_until_agents_release_it(monkeypatch):
    _use_encryption(monkeypatch)
    used = f"{REG}_used"
    assert _register_vendor(used).status_code == 201
    api_key, agent_id = _vendor_agent("Release Vendor", f"{REG}-release-key-1", used)

    blocked = client.delete(f"/v1/admin/model-providers/{used}", headers=ADMIN_HEADER)
    assert blocked.status_code == 409
    assert "still selected by 1 Agent(s); reassign them first" in blocked.json()["detail"]

    # A second reference is reported only after the Agents are gone: the checks are
    # ordered, so this asserts the Agent edge names every blocking column it sees.
    # The target model has to be one the derived catalog declares: the gate is on by default,
    # so an undeclared name here would fail as "not in catalog" instead of reaching the release.
    reassigned = client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"provider": "platform", "model": "gpt-4o-mini"},
    )
    assert reassigned.status_code == 200, reassigned.text
    assert client.delete(f"/v1/admin/model-providers/{used}", headers=ADMIN_HEADER).status_code == 204


def test_vendor_used_only_as_a_fallback_cannot_be_deleted_until_the_entry_is_removed(monkeypatch):
    _use_encryption(monkeypatch)
    tail = f"{REG}_tail"
    head = f"{REG}_head"
    assert _register_vendor(tail).status_code == 201
    assert _register_vendor(head, fallback_providers=[tail]).status_code == 201

    blocked = client.delete(f"/v1/admin/model-providers/{tail}", headers=ADMIN_HEADER)
    assert blocked.status_code == 409
    assert f"is a fallback for {head}; remove those entries first" in blocked.json()["detail"]

    release = client.patch(
        f"/v1/admin/model-providers/{head}", headers=ADMIN_HEADER, json={"fallback_providers": []}
    )
    assert release.status_code == 200
    assert release.json()["fallback_providers"] == []
    assert client.delete(f"/v1/admin/model-providers/{tail}", headers=ADMIN_HEADER).status_code == 204
    client.delete(f"/v1/admin/model-providers/{head}", headers=ADMIN_HEADER)


def test_sync_task_reports_the_answering_vendor_after_a_failover(monkeypatch):
    import httpx
    from app.database import SessionLocal
    from app.models import Task

    _use_encryption(monkeypatch)
    primary = f"{REG}_chain_a"
    backup = f"{REG}_chain_b"
    assert _register_vendor(backup).status_code == 201
    assert _register_vendor(primary, fallback_providers=[backup]).status_code == 201
    api_key, agent_id = _vendor_agent("Chain Vendor", f"{REG}-chain-key-1", primary)

    monkeypatch.setattr("app.providers.settings.model_provider_allow_private_networks", True)

    def fake_send(request, **kwargs):
        if primary in str(request.url):
            return httpx.Response(
                500, text="vendor is down", request=httpx.Request("POST", "http://vendor.invalid:9/v1/chat/completions")
            )
        return _vendor_answer("m1", "answered by the backup")

    with patch("app.providers.httpx.Client.send", side_effect=fake_send) as send:
        task = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "agent_id": agent_id,
                "input": {"prompt": "Hello"},
                "route": "assistant",
                "mode": "sync",
                "Idempotency-Key": None,
            },
        )

    assert task.status_code == 202, task.text
    body = task.json()
    assert body["status"] == "succeeded"
    assert body["result"]["provider"] == backup
    assert body["result"]["output"] == "answered by the backup"
    assert body["result"]["provider_attempts"] == [
        {
            "provider": primary,
            "model": "m1",
            "outcome": "failed",
            "detail": f"Model provider '{primary}' returned HTTP 500: vendor is down",
        },
        {"provider": backup, "model": "m1", "outcome": "succeeded"},
    ]
    assert [str(call.args[0].url) for call in send.call_args_list] == [
        f"http://vendor.invalid:9/{primary}/v1/chat/completions",
        f"http://vendor.invalid:9/{backup}/v1/chat/completions",
    ]
    assert f"{primary}-token" not in task.text
    db = SessionLocal()
    try:
        assert db.query(Task).filter(Task.id == body["id"]).one().result["provider"] == backup
    finally:
        db.close()
    client.delete(f"/v1/admin/model-providers/{primary}", headers=ADMIN_HEADER)
    client.delete(f"/v1/admin/model-providers/{backup}", headers=ADMIN_HEADER)


def test_model_route_overrides_the_agents_vendor_for_one_task(monkeypatch):
    from app import routing as routing_module
    from app.database import SessionLocal
    from app.models import Task

    _use_encryption(monkeypatch)
    own = f"{REG}_own_vendor"
    selected = f"{REG}_rule_vendor"
    assert _register_vendor(own).status_code == 201
    assert _register_vendor(selected, models=["m2"], default_model="m2").status_code == 201
    api_key, agent_id = _vendor_agent("Route Override Vendor", f"{REG}-routev-key-1", own)

    monkeypatch.setitem(
        routing_module._RULES,
        "model_routes",
        routing_module._compile_model_routes(
            [{"name": "aptest-rule", "pattern": "aptesttrigger", "provider": selected, "model": "m2"}],
            "unit-test",
        ),
    )

    monkeypatch.setattr("app.providers.settings.model_provider_allow_private_networks", True)
    with patch("app.providers.httpx.Client.send", return_value=_vendor_answer("m2", "routed answer")) as send:
        task = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "agent_id": agent_id,
                "input": {"prompt": "please aptesttrigger this"},
                "route": "assistant",
                "mode": "sync",
            },
        )

    assert task.status_code == 202, task.text
    body = task.json()
    assert body["result"]["output"] == "routed answer"
    assert body["result"]["provider"] == selected
    # The routing rule's vendor is dialled with its own token, never the Agent's.
    sent = send.call_args.args[0]
    assert str(sent.url) == f"http://vendor.invalid:9/{selected}/v1/chat/completions"
    assert sent.headers["Authorization"] == f"Bearer {selected}-token"
    db = SessionLocal()
    try:
        snapshot = db.query(Task).filter(Task.id == body["id"]).one().config_snapshot
    finally:
        db.close()
    assert snapshot["model_provider"] == selected
    assert snapshot["model"] == "m2"
    assert snapshot["model_route"] == {
        "name": "aptest-rule",
        "provider": selected,
        "model": "m2",
        "tier": None,
    }
    client.delete(f"/v1/admin/model-providers/{own}", headers=ADMIN_HEADER)
    client.delete(f"/v1/admin/model-providers/{selected}", headers=ADMIN_HEADER)


def test_task_without_any_vendor_token_is_refused_and_names_both_columns(monkeypatch):
    _use_encryption(monkeypatch)
    keyless = f"{REG}_keyless"
    assert _register_vendor(keyless, api_token=None).status_code == 201
    api_key, agent_id = _vendor_agent("Keyless Vendor", f"{REG}-keyless-key-1", keyless)

    with patch("app.providers.httpx.Client.send", side_effect=AssertionError("must not dial")) as post:
        task = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"agent_id": agent_id, "input": {"prompt": "Hello"}, "route": "assistant", "mode": "sync"},
        )

    # Accepted then failed in the resolution step: the missing token is named by both
    # columns it could have come from, and nothing is dialled to find out.
    assert task.status_code == 202, task.text
    body = task.json()
    assert body["status"] == "failed"
    assert "provider_attempts" not in body["result"]
    assert "neither the Agent token (agents.model_api_key_encrypted)" in body["error"]
    assert "model_providers.api_key_encrypted" in body["error"]
    assert f"'{keyless}'" in body["error"]
    assert body["config_snapshot"]["model_provider"] == keyless
    assert body["config_snapshot"]["model_api_key_configured"] is False
    assert post.call_count == 0
    client.delete(f"/v1/admin/model-providers/{keyless}", headers=ADMIN_HEADER)


def test_registering_a_vendor_inside_the_network_is_refused(monkeypatch):
    """The K4 screen's refusal direction: an endpoint that points back inside is not registrable.

    Every other case in this section registers on a host that cannot resolve, which passes the
    screen; none of them proved the screen says no. This one says no, then opens the documented
    escape hatch on the same payload so the refusal is attributable to the rule and not to the URL.
    """
    from app.config import settings

    _use_encryption(monkeypatch)
    private = f"{REG}_loopback"
    refused = _register_vendor(private, base_url="http://127.0.0.1:9/v1")
    assert refused.status_code == 422, refused.text
    detail = refused.json()["detail"]
    assert "resolves inside this network" in detail
    assert "MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS" in detail
    # Refused means not written: the row must not exist under either read shape.
    assert client.get(f"/v1/admin/model-providers/{private}", headers=ADMIN_HEADER).status_code == 404
    assert private not in [row["id"] for row in client.get(
        "/v1/admin/model-providers", headers=ADMIN_HEADER).json()]

    monkeypatch.setattr(settings, "model_provider_allow_private_networks", True)
    allowed = _register_vendor(private, base_url="http://127.0.0.1:9/v1")
    assert allowed.status_code == 201, allowed.text
    assert allowed.json()["base_url"] == "http://127.0.0.1:9/v1"
    client.delete(f"/v1/admin/model-providers/{private}", headers=ADMIN_HEADER)


def test_the_private_network_screen_refuses_every_internal_spelling_it_can_read(monkeypatch):
    """K4's second refusal direction: the screen reads the string, and refuses each internal form.

    ``url_is_publicly_routable`` deliberately never runs a resolver, so a domain that happens to
    answer with an internal address is not this rule's to catch -- that shape belongs to the
    dial-time pinning registered as N-7. What registration *can* decide from the text alone is an
    address literal in a denied range or a reserved ``localhost`` name, so those are enumerated
    here rather than one loopback literal standing in for all of them. Each refusal must also
    leave no row behind, and the two public shapes prove the screen is not refusing everything.
    """
    _use_encryption(monkeypatch)

    refused_shapes = {
        "loopback-name": "http://localhost:9/v1",
        "subdomain-of-localhost": "http://vendor.localhost/v1",
        "ipv6-loopback-literal": "http://[::1]:9/v1",
        "private-range-literal": "http://10.0.0.5:9/v1",
        "metadata-literal": "http://169.254.169.254/latest/meta-data",
    }
    for label, base_url in refused_shapes.items():
        provider_id = f"{REG}_k4_{label}"
        response = _register_vendor(provider_id, base_url=base_url)
        assert response.status_code == 422, f"{label}: {response.text}"
        assert "MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS" in response.json()["detail"], label
        assert client.get(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN_HEADER).status_code == 404

    for label, base_url in {
        "public-name": f"http://{REG}.vendor.example.invalid:9/v1",
        "public-literal": "http://93.184.216.34:9/v1",
    }.items():
        provider_id = f"{REG}_k4_{label}"
        allowed = _register_vendor(provider_id, base_url=base_url)
        assert allowed.status_code == 201, f"{label}: {allowed.text}"
        client.delete(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN_HEADER)
