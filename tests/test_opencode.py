import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import yaml

from app.config import settings
from app.opencode import opencode_completion, opencode_interrupt, opencode_runtime_health


class FakeEventResponse:
    def __init__(self, client):
        self.client = client
        self.status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def raise_for_status(self):
        return None

    def iter_lines(self):
        session_id = self.client.calls[0][2]["json"]["id"]
        prompt_id = self.client.calls[1][2]["json"]["id"]
        assistant = {
            "id": "msg_assistant",
            "role": "assistant",
            "parentID": self.client.assistant_parent_id_override or prompt_id,
            "time": {"created": 1},
        }
        events = [
            {
                "type": "message.updated",
                "properties": {"sessionID": session_id, "info": assistant},
            },
            {
                "type": "message.part.delta",
                "properties": {
                    "sessionID": session_id,
                    "messageID": "msg_assistant",
                    "field": "text",
                    "delta": "Implemented ",
                },
            },
            {
                "type": "message.part.delta",
                "properties": {
                    "sessionID": session_id,
                    "messageID": "msg_assistant",
                    "field": "text",
                    "delta": "successfully",
                },
            },
            {
                "type": "message.updated",
                "properties": {
                    "sessionID": session_id,
                    "info": {
                        **assistant,
                        "time": {"created": 1, "completed": 2},
                    },
                },
            },
        ]
        for event in events:
            yield f"data: {json.dumps({'payload': event})}"
            yield ""


class FakeClient:
    def __init__(self):
        self.calls = []
        self.stream_calls = []
        self.assistant_parent_id_override = None
        self.interrupt_status = 200
        self.diff_shape = "bare"
        self.diff_response_json = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def stream(self, method, url, **kwargs):
        self.stream_calls.append((method, url, kwargs))
        return FakeEventResponse(self)

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        request = httpx.Request(method, url)
        if url.endswith("/api/session"):
            return httpx.Response(200, json={"data": {"id": "session"}}, request=request)
        if url.endswith("/wait"):
            return httpx.Response(204, request=request)
        if url.endswith("/interrupt"):
            if self.interrupt_status == 204:
                return httpx.Response(204, request=request)
            return httpx.Response(self.interrupt_status, json={"interrupted": True}, request=request)
        if url.endswith("/message"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "info": {
                                "role": "assistant",
                                "cost": 0.25,
                                "tokens": {"input": 12, "output": 8},
                            },
                            "parts": [{"type": "text", "text": "Implemented successfully"}],
                        }
                    ]
                },
                request=request,
            )
        if url.endswith("/diff"):
            rows = [
                {
                    "file": "src/main.py",
                    "patch": "@@ -1 +1 @@",
                    "additions": 1,
                    "deletions": 0,
                    "status": "modified",
                }
            ]
            self.diff_response_json = rows if self.diff_shape == "bare" else {"data": rows}
            return httpx.Response(200, json=self.diff_response_json, request=request)
        return httpx.Response(200, json={"data": {}}, request=request)


def test_opencode_completion_creates_idempotent_session_prompt_and_returns_text(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    text_deltas = []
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
            on_text_delta=text_deltas.append,
        )

    assert result["output"] == "Implemented successfully"
    assert "".join(text_deltas) == result["output"]
    assert result["provider"] == "opencode"
    assert result["cost"] == 0.25
    assert result["usage"] == {"input": 12, "output": 8}
    assert [call[0] for call in client.calls] == ["POST", "POST", "GET", "GET"]
    assert client.calls[1][1].endswith("/prompt")
    assert client.stream_calls[0][0:2] == ("GET", "http://opencode:4096/global/event")
    create_payload = client.calls[0][2]["json"]
    prompt_payload = client.calls[1][2]["json"]
    assert create_payload["location"]["directory"] == "/workspace"
    assert create_payload["id"].startswith("ses_")
    assert prompt_payload["id"].startswith("msg_")
    assert prompt_payload["prompt"]["text"] == "Fix the bug"
    assert prompt_payload["prompt"]["files"] == files
    assert result["changes"][0]["file"] == "src/main.py"
    assert client.calls[-1][1].endswith(f"/session/{create_payload['id']}/diff")
    assert isinstance(client.diff_response_json, list), "OpenCode 1.19.6 returns the diff as a bare array"
    assert result["warnings"] == []


def test_opencode_completion_accepts_wrapped_diff_payload(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.diff_shape = "wrapped"

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-1",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096",
        )

    assert not isinstance(client.diff_response_json, list)
    assert result["changes"] == [
        {
            "file": "src/main.py",
            "patch": "@@ -1 +1 @@",
            "additions": 1,
            "deletions": 0,
            "status": "modified",
        }
    ]
    assert result["warnings"] == []


def test_opencode_completion_rejects_assistant_message_for_another_prompt(monkeypatch):
    from app.opencode import OpenCodeError

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    client = FakeClient()
    client.assistant_parent_id_override = "msg_unrelated"

    with patch("app.opencode.httpx.Client", return_value=client):
        with pytest.raises(OpenCodeError, match="ended before"):
            opencode_completion(
                tenant_id="tenant-1",
                agent_id="agent-1",
                external_session_id="session-1",
                task_id="task-1",
                prompt="Fix the bug",
                opencode_base_url="http://opencode:4096",
            )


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


def test_opencode_interrupt_accepts_empty_204_response(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    client = FakeClient()
    client.interrupt_status = 204

    with patch("app.opencode.httpx.Client", return_value=client):
        assert opencode_interrupt(
            "tenant-1",
            "agent-1",
            "session-1",
            "http://opencode:4096",
        )


def test_compose_protects_each_opencode_server_with_server_password_env():
    root = Path(__file__).resolve().parents[1]
    configurations = [
        (
            root / "docker-compose.yml",
            "opencode",
            "${OPENCODE_AGENT_DEFAULT_API_KEY:-}",
        ),
        (
            root / "deploy/docker-compose.agent2.example.yml",
            "opencode-agent-2",
            "${OPENCODE_AGENT_2_API_KEY:-}",
        ),
    ]

    for path, service_name, provider_key in configurations:
        config = yaml.safe_load(path.read_text())
        service = config["services"][service_name]
        environment = service["environment"]
        assert "OPENCODE_SERVER_PASSWORD" in environment
        assert "OPENCODE_PASSWORD" not in environment
        assert environment["OPENAI_API_KEY"] == provider_key
        assert service["image"] == "${OPENCODE_IMAGE:-ghcr.io/anomalyco/opencode:1.19.6}"
        provider_config = json.loads(environment["OPENCODE_CONFIG_CONTENT"])
        assert provider_config["provider"]["openai"]["options"]["baseURL"] == (
            "${OPENAI_API_BASE:-https://api.openai.com/v1}"
        )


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
