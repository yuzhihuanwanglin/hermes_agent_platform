import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import yaml

from app.config import settings
from app.opencode import (
    OpenCodeCancelled,
    OpenCodeError,
    OpenCodeModelFailure,
    OpenCodeStreamFailure,
    OpenCodeTurnTimeout,
    _post_read_timeout,
    opencode_completion,
    opencode_interrupt,
    opencode_runtime_health,
    session_id_for,
)


class SteppingClock:
    """Stand-in for time.monotonic: every read advances the wall clock by a fixed step."""

    def __init__(self, start: float = 0.0, step: float = 1.0):
        self._value = start
        self.step = step

    def monotonic(self) -> float:
        self._value += self.step
        return self._value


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
        for event in self.client.events(session_id, prompt_id):
            yield f"data: {json.dumps({'payload': event})}"
            yield ""

    @staticmethod
    def _v2_events(session_id, prompt_id, finish="stop"):
        base = {"sessionID": session_id, "timestamp": "2026-12-18T01:44:22.986Z"}
        assistant = {
            "id": "msg_v2_assistant",
            "time": {"created": 1},
            "type": "assistant",
            "agent": "build",
            "model": {"id": "gpt-4.1", "providerID": "openai"},
            "content": [],
        }
        events = [
            {"type": "session.next.prompt.admitted", "properties": {
                **base, "messageID": prompt_id, "prompt": {"text": "Fix the bug"}, "delivery": "queue"}},
            {"type": "session.next.prompted", "properties": {
                **base, "messageID": prompt_id, "prompt": {"text": "Fix the bug"}, "delivery": "queue"}},
            {"type": "session.next.step.started", "properties": {
                **base, "assistantMessageID": assistant["id"], "agent": "build",
                "model": assistant["model"], "snapshot": "6a200011"}},
            {"type": "session.next.text.started", "properties": {
                **base, "assistantMessageID": assistant["id"], "textID": "part_1"}},
            {"type": "session.next.text.delta", "properties": {
                **base, "assistantMessageID": assistant["id"], "textID": "part_1", "delta": "Implemented "}},
            {"type": "session.next.text.delta", "properties": {
                **base, "assistantMessageID": assistant["id"], "textID": "part_1", "delta": "successfully"}},
            {"type": "session.next.text.ended", "properties": {
                **base, "assistantMessageID": assistant["id"], "textID": "part_1",
                "text": "Implemented successfully"}},
        ]
        if finish is None:
            events.append({"type": "session.next.step.failed", "properties": {
                **base, "assistantMessageID": assistant["id"],
                "error": {"type": "unknown", "message": "HTTP transport failed"}}})
        else:
            events.append({"type": "session.next.step.ended", "properties": {
                **base, "assistantMessageID": assistant["id"], "finish": finish, "cost": 0.25,
                "tokens": {"input": 12, "output": 8, "reasoning": 0, "cache": {"read": 0, "write": 0}},
                "snapshot": {"start": "6a200011"}, "files": []}})
        return events


class FakeClient:
    def __init__(self):
        self.calls = []
        self.stream_calls = []
        self.assistant_parent_id_override = None
        self.interrupt_status = 200
        self.diff_shape = "bare"
        self.diff_response_json = None
        self.diff_request_params = None
        self.event_shape = "legacy"
        self.message_shape = "legacy"
        self.timeout_url_suffix = None
        self.events_yielded = 0

    def events(self, session_id, prompt_id):
        if self.event_shape == "v1_multistep":
            return self._v1_multistep_events(session_id, prompt_id)
        if self.event_shape == "v2":
            return FakeEventResponse._v2_events(session_id, prompt_id)
        if self.event_shape == "v2_failed":
            return FakeEventResponse._v2_events(session_id, prompt_id, finish=None)
        if self.event_shape == "heartbeat":
            return [
                {"type": "server.heartbeat", "properties": {"timestamp": "2026-12-18T01:44:22.986Z"}}
                for _ in range(6)
            ]
        if self.event_shape == "read_timeout":
            raise httpx.ReadTimeout("no bytes before the read timeout")
        assistant = {
            "id": "msg_assistant",
            "role": "assistant",
            "parentID": self.assistant_parent_id_override or prompt_id,
            "time": {"created": 1},
        }
        return [
            {"type": "message.updated", "properties": {"sessionID": session_id, "info": assistant}},
            {"type": "message.part.delta", "properties": {
                "sessionID": session_id, "messageID": "msg_assistant", "field": "text",
                "delta": "Implemented "}},
            {"type": "message.part.delta", "properties": {
                "sessionID": session_id, "messageID": "msg_assistant", "field": "text",
                "delta": "successfully"}},
            {"type": "message.updated", "properties": {
                "sessionID": session_id,
                "info": {**assistant, "time": {"created": 1, "completed": 2}}}},
        ]

    def _v1_multistep_events(self, session_id, prompt_id):
        """One turn whose first assistant message is a tool step: it reports time.completed early."""
        base = {"sessionID": session_id}
        step_row = {"id": "msg_step_one", "role": "assistant", "parentID": prompt_id}
        final_row = {"id": "msg_step_two", "role": "assistant", "parentID": prompt_id}
        events = [
            {"type": "message.updated", "properties": {
                **base, "info": {**step_row, "time": {"created": 1, "completed": 2}}}},
            {"type": "message.part.delta", "properties": {
                **base, "messageID": "msg_step_two", "field": "text", "delta": "Final answer"}},
            {"type": "message.updated", "properties": {
                **base, "info": {**final_row, "time": {"created": 3, "completed": 4}}}},
            {"type": "session.idle", "properties": base},
        ]
        for event in events:
            self.events_yielded += 1
            yield event

    def v2_rows(self):
        return [
            {
                "id": "msg_v2_assistant",
                "time": {"created": 1, "completed": 2},
                "type": "assistant",
                "agent": "build",
                "model": {"id": "gpt-4.1", "providerID": "openai"},
                "content": [{"type": "text", "id": "part_1", "text": "Implemented successfully"}],
                "finish": "stop",
                "cost": 0.25,
                "tokens": {"input": 12, "output": 8, "reasoning": 0,
                           "cache": {"read": 0, "write": 0}},
            },
            {"id": "msg_v2_user", "time": {"created": 1}, "type": "user", "text": "Fix the bug"},
        ]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def stream(self, method, url, **kwargs):
        self.stream_calls.append((method, url, kwargs))
        return FakeEventResponse(self)

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.timeout_url_suffix and url.endswith(self.timeout_url_suffix):
            raise httpx.ConnectTimeout("no response before the request timeout")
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
            if self.message_shape in ("v2", "v2_error"):
                rows = self.v2_rows()
                if self.message_shape == "v2_error":
                    rows[0] = {
                        "id": "msg_v2_assistant",
                        "time": {"created": 1, "completed": 2},
                        "type": "assistant",
                        "agent": "build",
                        "model": {"id": "gpt-4.1", "providerID": "openai"},
                        "content": [],
                        "snapshot": {"start": "6a200011"},
                        "finish": "error",
                        "error": {"type": "unknown", "message": "HTTP transport failed"},
                    }
                return httpx.Response(200, json={"data": rows}, request=request)
            if self.message_shape == "v1_multistep":
                rows = [
                    {
                        "info": {"role": "assistant", "cost": 0.25,
                                 "tokens": {"input": 12, "output": 8}},
                        "parts": [{"type": "text", "text": "Final answer"}],
                    },
                    {
                        "info": {"role": "assistant", "cost": 0.1,
                                 "tokens": {"input": 6, "output": 3}},
                        "parts": [{"type": "text", "text": "Reading the file."}],
                    },
                ]
                if self.events_yielded < 3:
                    rows = rows[1:]
                return httpx.Response(200, json={"data": rows}, request=request)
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
            self.diff_request_params = kwargs.get("params")
            if self.diff_shape == "error":
                return httpx.Response(500, text="upstream exploded", request=request)
            rows = (
                []
                if self.diff_shape == "empty"
                else [
                    {
                        "file": "src/main.py",
                        "patch": "@@ -1 +1 @@",
                        "additions": 1,
                        "deletions": 0,
                        "status": "modified",
                    }
                ]
            )
            self.diff_response_json = (
                rows if self.diff_shape in ("bare", "empty") else {"data": rows}
            )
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
    assert client.diff_request_params == {"messageID": prompt_payload["id"]}, (
        "OpenCode 1.19.6 returns an empty diff unless the turn's user message id is passed"
    )
    assert isinstance(client.diff_response_json, list), "OpenCode 1.19.6 returns the diff as a bare array"
    assert result["warnings"] == []


def test_opencode_completion_waits_for_idle_after_an_intermediate_completed_step(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.event_shape = "v1_multistep"
    client.message_shape = "v1_multistep"
    text_deltas = []

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-multistep",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
            on_text_delta=text_deltas.append,
        )

    assert client.events_yielded == 4, (
        "time.completed on the tool step must not close the stream; the turn ends on session.idle"
    )
    assert "".join(text_deltas) == "Final answer"
    assert result["output"] == "Final answer"
    assert result["cost"] == 0.25


def test_opencode_completion_reads_v2_events_and_flat_assistant_row(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.event_shape = "v2"
    client.message_shape = "v2"
    text_deltas = []

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-v2",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
            on_text_delta=text_deltas.append,
        )

    assert result["output"] == "Implemented successfully"
    assert "".join(text_deltas) == "Implemented successfully"
    assert result["cost"] == 0.25
    assert result["usage"] == {"input": 12, "output": 8, "reasoning": 0,
                               "cache": {"read": 0, "write": 0}}
    assert client.diff_request_params == {"messageID": client.calls[1][2]["json"]["id"]}


def test_opencode_completion_raises_as_soon_as_v2_reports_a_failed_step(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.event_shape = "v2_failed"
    client.message_shape = "v2_error"

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        pytest.raises(OpenCodeError, match="OpenCode assistant turn failed"),
    ):
        opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-v2-failed",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )

    assert [call[0] for call in client.calls] == ["POST", "POST"], (
        "a failed step must end the turn without waiting for the message and diff reads"
    )


def test_opencode_completion_surfaces_the_v2_row_error_when_the_step_claimed_success(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.event_shape = "v2"
    client.message_shape = "v2_error"

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        pytest.raises(OpenCodeError, match="OpenCode assistant turn ended with an error"),
    ):
        opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-v2-row-error",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )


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
    assert client.diff_request_params == {"messageID": client.calls[1][2]["json"]["id"]}
    assert result["warnings"] == []


def test_opencode_completion_records_empty_diff_without_warning(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.diff_shape = "empty"

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-1",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096",
        )

    assert result["changes"] == []
    assert client.diff_response_json == []
    assert client.diff_request_params == {"messageID": client.calls[1][2]["json"]["id"]}
    assert result["warnings"] == []


def test_opencode_completion_degrades_failed_diff_to_warning(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.diff_shape = "error"

    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-1",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096",
        )

    assert result["output"] == "Implemented successfully"
    assert result["changes"] is None
    assert client.diff_request_params == {"messageID": client.calls[1][2]["json"]["id"]}
    assert len(result["warnings"]) == 1
    assert "HTTP 500" in result["warnings"][0]


def test_opencode_completion_rejects_assistant_message_for_another_prompt(monkeypatch):
    from app.opencode import OpenCodeError

    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.assistant_parent_id_override = "msg_unrelated"

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        pytest.raises(OpenCodeError, match="ended before"),
    ):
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
        # OpenCode 1.19.6 ignores OPENCODE_CONFIG_CONTENT; the provider endpoint lives in the config volume.
        assert "OPENCODE_CONFIG_CONTENT" not in environment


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


def test_opencode_turn_deadline_ends_the_stream_despite_heartbeats(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    monkeypatch.setattr(settings, "opencode_timeout_seconds", 270)
    monkeypatch.setattr(settings, "opencode_turn_timeout_seconds", 5)
    monkeypatch.setattr(settings, "opencode_health_timeout_seconds", 5)
    client = FakeClient()
    client.event_shape = "heartbeat"
    client.interrupt_status = 204
    clock = SteppingClock(start=0.0, step=1.0)

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        patch("app.opencode.time.monotonic", clock.monotonic),
        pytest.raises(OpenCodeTurnTimeout, match="interrupt accepted") as excinfo,
    ):
        opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-timeout",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )

    stream_timeout = client.stream_calls[0][2]["timeout"]
    assert 0 < stream_timeout <= 5, (
        "the event stream read timeout must be clamped to the remaining turn budget, not the 270 s read timeout"
    )
    assert [call[1].rsplit("/", 1)[-1] for call in client.calls] == ["session", "prompt", "interrupt"], (
        "a timed out turn releases the runtime side turn and stops before reading back messages"
    )
    assert client.calls[-1][2]["timeout"] == 5.0
    assert not isinstance(excinfo.value, OpenCodeStreamFailure)


def test_opencode_stream_read_timeout_inside_the_budget_is_a_stream_failure(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    monkeypatch.setattr(settings, "opencode_timeout_seconds", 45)
    monkeypatch.setattr(settings, "opencode_turn_timeout_seconds", 240)
    client = FakeClient()
    client.event_shape = "read_timeout"

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        pytest.raises(OpenCodeStreamFailure, match="read timed out") as excinfo,
    ):
        opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-read-timeout",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )

    assert client.stream_calls[0][2]["timeout"] == 45.0
    assert not any(call[1].endswith("/interrupt") for call in client.calls), (
        "a read timeout inside the budget is a stream failure, not an expired turn"
    )
    assert not isinstance(excinfo.value, OpenCodeTurnTimeout)


def test_opencode_model_failure_is_distinct_from_stream_and_timeout(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    client = FakeClient()
    client.event_shape = "v2_failed"
    client.message_shape = "v2_error"

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        pytest.raises(OpenCodeModelFailure, match="OpenCode assistant turn failed") as excinfo,
    ):
        opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-model-failure",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )

    assert not isinstance(excinfo.value, (OpenCodeStreamFailure, OpenCodeTurnTimeout))


def test_opencode_expired_budget_before_prompt_submission_is_reported_as_timeout(monkeypatch):
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    monkeypatch.setattr(settings, "opencode_timeout_seconds", 270)
    monkeypatch.setattr(settings, "opencode_turn_timeout_seconds", 5)
    client = FakeClient()
    client.timeout_url_suffix = "/api/session"
    clock = SteppingClock(start=0.0, step=10.0)

    with (
        patch("app.opencode.httpx.Client", return_value=client),
        patch("app.opencode.time.monotonic", clock.monotonic),
        pytest.raises(OpenCodeTurnTimeout, match="before the prompt was submitted"),
    ):
        opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-budget-expired",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
        )

    assert [call[1].rsplit("/", 1)[-1] for call in client.calls] == ["session"]


def test_post_turn_reads_stay_inside_the_task_runtime_budget(monkeypatch):
    monkeypatch.setattr(settings, "opencode_timeout_seconds", 270)
    monkeypatch.setattr(settings, "task_max_runtime_seconds", 300)
    for elapsed, expected in ((0, 270.0), (250, 50.0), (299, 1.0), (400, 1.0)):
        with patch("app.opencode.time.monotonic", lambda elapsed=elapsed: float(elapsed)):
            assert _post_read_timeout(0.0) == expected, f"{elapsed} s elapsed into the task"


# --------------------------------------------------------------------------- #
# The two-layer naming rule as behaviour: a Hermes Provider id inside the Agent's
# model text is never an OpenCode providerID; only the registry row's
# runtime_provider_ref may bridge to the runtime side.
# --------------------------------------------------------------------------- #


def _reference(monkeypatch, model, runtime_provider_ref, *, configured, deployment):
    from app.opencode import _model_reference

    monkeypatch.setattr(settings, "opencode_model", configured)
    monkeypatch.setattr(settings, "opencode_provider", deployment)
    return _model_reference(model, runtime_provider_ref)


def test_runtime_provider_ref_is_the_only_bridge_to_the_opencode_provider(monkeypatch):
    assert _reference(monkeypatch, "qwen/qwen-plus", "oc-bridge", configured="gpt-4.1", deployment="hermes") == {
        "providerID": "oc-bridge",
        "id": "qwen-plus",
    }


def test_the_business_provider_segment_never_becomes_the_runtime_provider(monkeypatch):
    assert _reference(monkeypatch, "qwen/qwen-plus", None, configured="gpt-4.1", deployment="hermes") == {
        "providerID": "hermes",
        "id": "qwen-plus",
    }
    assert _reference(
        monkeypatch, "deepseek/deepseek-reasoner#fast", None, configured="gpt-4.1", deployment="hermes"
    ) == {
        "providerID": "hermes",
        "id": "deepseek-reasoner",
        "variant": "fast",
    }


def test_an_empty_business_model_falls_back_to_the_deployment_default(monkeypatch):
    assert _reference(monkeypatch, "", "   ", configured="hermes/gpt-4.1", deployment="hermes") == {
        "providerID": "hermes",
        "id": "gpt-4.1",
    }
    assert _reference(monkeypatch, None, None, configured="hermes/gpt-4.1", deployment="hermes") == {
        "providerID": "hermes",
        "id": "gpt-4.1",
    }


def test_a_deployment_default_without_a_model_segment_cannot_cover_an_empty_agent_model(monkeypatch):
    with pytest.raises(OpenCodeError, match="OpenCode model identifier is empty"):
        _reference(monkeypatch, None, None, configured="gpt-4.1", deployment="hermes")


def test_the_runtime_reference_text_keeps_the_provider_segment(monkeypatch):
    from app.opencode import model_reference_text

    monkeypatch.setattr(settings, "opencode_model", "gpt-4.1")
    monkeypatch.setattr(settings, "opencode_provider", "hermes")
    assert model_reference_text("m1", "oc-x") == "oc-x/m1"
    assert model_reference_text("qwen/m1", None) == "hermes/m1"
    assert model_reference_text("qwen/m1#slow", None) == "hermes/m1#slow"


def test_a_missing_deployment_provider_names_both_settings(monkeypatch):
    with pytest.raises(OpenCodeError, match="OpenCode provider identifier is empty"):
        _reference(monkeypatch, "m1", None, configured="", deployment="")


def test_an_empty_model_in_the_deployment_default_names_both_settings(monkeypatch):
    with pytest.raises(OpenCodeError, match="OpenCode model identifier is empty"):
        _reference(monkeypatch, "", None, configured="openai/", deployment="")


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("/qwen/", "empty segment around"),
        ("qwen/", "empty segment around"),
        ("m1#", "empty variant segment"),
    ],
)
def test_a_malformed_business_model_is_rejected_before_the_runtime_call(monkeypatch, model, expected):
    with pytest.raises(OpenCodeError, match=expected):
        _reference(monkeypatch, model, None, configured="gpt-4.1", deployment="hermes")


def test_a_multi_segment_name_outside_the_registry_stays_one_bare_model(monkeypatch):
    # Vendors such as OpenRouter name their models ``<namespace>/<id>``, so a leading segment that
    # is not a built-in Hermes Provider id belongs to the model and must survive untouched.
    assert _reference(monkeypatch, "a/b/c", None, configured="gpt-4.1", deployment="hermes") == {
        "providerID": "hermes",
        "id": "a/b/c",
    }

def _run_cancel_case(monkeypatch, *, interrupt_status, cancel_mid_stream):
    """Drive one cancelled turn and return the fake client so the caller can read the call order."""
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    monkeypatch.setattr(settings, "opencode_turn_timeout_seconds", 240)
    monkeypatch.setattr(settings, "opencode_health_timeout_seconds", 5)
    client = FakeClient()
    client.interrupt_status = interrupt_status

    def raise_when_streamed(delta):
        if delta:
            raise OpenCodeCancelled("OpenCode task was cancelled")

    with patch("app.opencode.httpx.Client", return_value=client):
        with pytest.raises(OpenCodeCancelled) as excinfo:
            opencode_completion(
                tenant_id="tenant-1",
                agent_id="agent-1",
                external_session_id="session-1",
                task_id="task-cancel",
                prompt="Fix the bug",
                opencode_base_url="http://opencode:4096/",
                cancelled_check=(lambda: False) if cancel_mid_stream else (lambda: True),
                on_text_delta=raise_when_streamed if cancel_mid_stream else None,
            )
    return client, excinfo


def test_a_cancel_seen_mid_stream_also_interrupts_the_runtime_turn(monkeypatch):
    client, excinfo = _run_cancel_case(monkeypatch, interrupt_status=204, cancel_mid_stream=True)

    assert [call[1].rsplit("/", 1)[-1] for call in client.calls] == ["session", "prompt", "interrupt"], (
        "the cancelled turn must release the runtime side turn and stop before reading messages back"
    )
    assert "interrupt accepted" in str(excinfo.value)


def test_a_cancel_seen_before_submission_still_releases_the_runtime_turn(monkeypatch):
    client, excinfo = _run_cancel_case(monkeypatch, interrupt_status=200, cancel_mid_stream=False)

    assert [call[1].rsplit("/", 1)[-1] for call in client.calls] == ["session", "interrupt"]
    assert "before prompt submission" in str(excinfo.value)
    assert "interrupt accepted" in str(excinfo.value)


def test_an_uncancelled_turn_never_interrupts_the_runtime(monkeypatch):
    # Negative control for the two cases above: without a cancel the interrupt route stays unused.
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_model", "openai/gpt-4.1")
    monkeypatch.setattr(settings, "opencode_turn_timeout_seconds", 240)
    client = FakeClient()
    with patch("app.opencode.httpx.Client", return_value=client):
        result = opencode_completion(
            tenant_id="tenant-1",
            agent_id="agent-1",
            external_session_id="session-1",
            task_id="task-no-cancel",
            prompt="Fix the bug",
            opencode_base_url="http://opencode:4096/",
            cancelled_check=lambda: False,
        )
    assert result["output"] == "Implemented successfully"
    assert not any(call[1].endswith("/interrupt") for call in client.calls)


def test_two_agents_never_share_one_runtime_session():
    first = session_id_for("tenant-1", "agent-1")
    second = session_id_for("tenant-1", "agent-2")
    other_tenant = session_id_for("tenant-2", "agent-1")
    assert len({first, second, other_tenant}) == 3
    assert session_id_for("tenant-1", "agent-1", "chat-9") not in {first, second, other_tenant}
