from unittest.mock import patch

import httpx

from app.config import settings
from app.opencode import opencode_completion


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
        return httpx.Response(200, json={"data": {}}, request=request)


def test_opencode_completion_creates_idempotent_session_prompt_and_returns_text(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-1",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )

    assert result["output"] == "Implemented successfully"
    assert result["provider"] == "opencode"
    assert [call[0] for call in client.calls] == ["POST", "POST", "POST", "GET"]
    create_payload = client.calls[0][2]["json"]
    prompt_payload = client.calls[1][2]["json"]
    assert create_payload["location"]["directory"] == "/workspace"
    assert create_payload["id"].startswith("ses_")
    assert prompt_payload["id"].startswith("msg_")
    assert prompt_payload["text"] == "Fix the bug"
