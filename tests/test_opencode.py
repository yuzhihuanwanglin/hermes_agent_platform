from unittest.mock import patch

import httpx
import pytest

from app.config import settings
from app.opencode import opencode_completion, opencode_interrupt, opencode_runtime_health


class FakeClient:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        request = httpx.Request(method, url)
        if url.endswith("/api/session"):
            return httpx.Response(200, json={"data": {"id": "session"}}, request=request)
        if url.endswith("/wait"):
            return httpx.Response(204, request=request)
        if url.endswith("/interrupt"):
            return httpx.Response(200, json={"interrupted": True}, request=request)
        if url.endswith("/message"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "info": {"role": "assistant"},
                            "parts": [{"type": "text", "text": "Implemented successfully"}],
                        }
                    ]
                },
                request=request,
            )
        if url.endswith("/diff"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "file": "src/main.py",
                            "patch": "@@ -1 +1 @@",
                            "additions": 1,
                            "deletions": 0,
                            "status": "modified",
                        }
                    ]
                },
                request=request,
            )
        return httpx.Response(200, json={"data": {}}, request=request)


def test_opencode_completion_creates_idempotent_session_prompt_and_returns_text(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    files = [{
        "uri": "data:text/plain;base64,aGVsbG8=",
        "source": {"type": "inline"},
        "name": "notes.txt",
    }]

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-1",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
            files=files,
        )

    assert result["output"] == "Implemented successfully"
    assert result["provider"] == "opencode"
    assert [call[0] for call in client.calls] == ["POST", "POST", "POST", "GET", "GET"]
    create_payload = client.calls[0][2]["json"]
    prompt_payload = client.calls[1][2]["json"]
    assert create_payload["location"]["directory"] == "/workspace"
    assert create_payload["id"].startswith("ses_")
    assert prompt_payload["id"].startswith("msg_")
    assert prompt_payload["text"] == "Fix the bug"
    assert prompt_payload["files"] == files
    assert result["changes"][0]["file"] == "src/main.py"
    assert result["warnings"] == []


def test_runtime_health_and_interrupt_use_authenticated_api(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    client = FakeClient()

    with patch("app.opencode.httpx.Client", return_value=client):
        opencode_runtime_health("http://opencode:4096")
        interrupted = opencode_interrupt(
            "tenant-1",
            "agent-1",
            "session-1",
            "http://opencode:4096",
        )

    assert interrupted is True
    assert client.calls[0][0:2] == ("GET", "http://opencode:4096/api/session")
    assert client.calls[1][0] == "POST"
    assert client.calls[1][1].endswith("/interrupt")


def test_opencode_attachments_are_tenant_scoped_and_inline(monkeypatch, tmp_path):
    from app.database import SessionLocal
    from app.execution import _opencode_attachments
    from app.models import Task
    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "file_storage_root", str(tmp_path))
    client = TestClient(fastapi_app)
    tenant = client.post(
        "/v1/admin/tenants",
        headers={"Authorization": "Bearer change-me"},
        json={"name": "Attachment Tenant", "api_key": "attachment-api-key-123"},
    )
    uploaded = client.post(
        "/v1/files",
        headers={"Authorization": "Bearer attachment-api-key-123"},
        files={"upload": ("notes.txt", b"hello", "text/plain")},
    )
    assert tenant.status_code == 201
    assert uploaded.status_code == 200

    db = SessionLocal()
    try:
        task = Task(
            tenant_id=tenant.json()["id"],
            input={"file_ids": [uploaded.json()["id"]]},
        )
        attachments = _opencode_attachments(db, task)
        assert attachments[0]["uri"] == "data:text/plain;base64,aGVsbG8="
        assert attachments[0]["source"] == {"type": "inline"}
        assert attachments[0]["name"] == "notes.txt"

        foreign_task = Task(
            tenant_id="another-tenant",
            input={"file_ids": [uploaded.json()["id"]]},
        )
        with pytest.raises(ValueError, match="another tenant"):
            _opencode_attachments(db, foreign_task)
    finally:
        db.close()
