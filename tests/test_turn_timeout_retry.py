"""OpenCode turn-budget tests: one budget expiry buys one prompt, and one attempt owns one transcript.

The owner ruling (12-23) is that ``OpenCodeTurnTimeout`` is non-retryable by default. Absence of a
first token proves nothing about whether the vendor served the request, and a runtime turn may have
written files already, so re-queueing the task would dial the vendor a second time and replay those
side effects. These cases hold that boundary; the paired control leg proves the gate is
exception-specific rather than a worker that never retries.
"""

import itertools
from unittest.mock import patch

import pytest
from celery.exceptions import Retry
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal
from app.execution import execute_task
from app.main import app
from app.models import Task
from app.opencode import OpenCodeStreamFailure, OpenCodeTurnTimeout

client = TestClient(app)

ADMIN = {"Authorization": "Bearer change-me"}


_runtime_seq = itertools.count(1)


@pytest.fixture
def coding_runtime(monkeypatch, tmp_path):
    """Give the coding route a runtime it can bind to; the vendor call itself is always stubbed.

    Each test gets its own host because one OpenCode runtime may be assigned to only one Agent,
    and the suite shares a database across tests.
    """
    host = f"turn-budget-runtime-{next(_runtime_seq)}"
    monkeypatch.setattr(settings, "opencode_password", "test-password")
    monkeypatch.setattr(settings, "opencode_workspace_root", str(tmp_path))
    monkeypatch.setattr(settings, "opencode_runtime_hosts", host)
    return tmp_path, host


def _coding_agent(api_key: str, tenant_name: str, workspace: str, runtime: tuple) -> str:
    root, host = runtime
    (root / workspace).mkdir(parents=True, exist_ok=True)
    tenant = client.post(
        "/v1/admin/tenants",
        headers=ADMIN,
        json={"name": tenant_name, "api_key": api_key, "concurrency_limit": 10},
    )
    assert tenant.status_code == 201, tenant.text
    agent = client.post(
        "/v1/agents",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"name": f"{tenant_name} agent", "model": "gpt-4o-mini"},
    )
    assert agent.status_code == 201, agent.text
    bound = client.patch(
        f"/v1/admin/agents/{agent.json()['id']}/coding-runtime",
        headers=ADMIN,
        json={"workspace_path": workspace, "opencode_url": f"http://{host}:4096"},
    )
    assert bound.status_code == 200, bound.text
    return agent.json()["id"]


def _queue_coding_task(api_key: str, agent_id: str, idempotency: str) -> str:
    with patch("app.routes.tasks.execute_task_by_id.apply_async"):
        created = client.post(
            "/v1/tasks",
            headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": idempotency},
            json={"agent_id": agent_id, "route": "coding", "mode": "async",
                  "input": {"prompt": "Write two files then stop."}},
        )
    assert created.status_code == 202, created.text
    assert created.json()["config_snapshot"]["execution_backend"] == "opencode"
    return created.json()["id"]


def _row(task_id: str) -> Task:
    db = SessionLocal()
    try:
        return db.query(Task).filter(Task.id == task_id).one()
    finally:
        db.close()


def _worker_runner(monkeypatch, retries: list[str]):
    """Bind the real Celery task body and record any retry it schedules instead of publishing one."""
    from app.worker import execute_task_by_id as worker_execute

    def record_retry(*_args, **_kwargs):
        retries.append("scheduled")
        raise Retry("retry scheduled")

    monkeypatch.setattr(worker_execute, "retry", record_retry)
    monkeypatch.setattr(settings, "task_retry_limit", 3)
    return worker_execute


def test_a_turn_timeout_settles_the_row_without_a_second_prompt(coding_runtime, monkeypatch, caplog):
    import logging

    api_key = "turn-budget-key-1"
    agent_id = _coding_agent(api_key, "Turn Budget One", "tb-one", coding_runtime)
    task_id = _queue_coding_task(api_key, agent_id, "tb-one")

    dials: list[dict] = []

    def timeout(**kwargs):
        dials.append(kwargs)
        raise OpenCodeTurnTimeout(
            "OpenCode assistant turn exceeded the 240-second wall-clock budget; "
            "event stream closed, interrupt accepted"
        )

    retries: list[str] = []
    worker_execute = _worker_runner(monkeypatch, retries)
    caplog.set_level(logging.INFO, logger="hermes.audit")
    with patch("app.execution.opencode_completion", side_effect=timeout):
        worker_execute(task_id)

    settled = _row(task_id)
    assert len(dials) == 1, "a budget expiry must submit the prompt once, not once per attempt"
    assert retries == [], "the turn budget is not an auto-retryable failure"
    assert settled.status == "timed_out", settled.error
    assert settled.completed_at is not None
    assert "wall-clock budget" in settled.error
    assert "interrupt accepted" in settled.error, "the interrupt outcome stays readable to the tenant"
    events = [getattr(record, "audit_event", "") for record in caplog.records]
    assert "task_retry_suppressed_turn_timeout" in events, events


def test_a_turn_timeout_after_tokens_and_tools_is_still_not_retried(
    coding_runtime, monkeypatch, caplog
):
    """The ruling's hard case: text (and therefore tool work) already landed on this attempt."""
    import logging

    api_key = "turn-budget-key-2"
    agent_id = _coding_agent(api_key, "Turn Budget Two", "tb-two", coding_runtime)
    task_id = _queue_coding_task(api_key, agent_id, "tb-two")

    dials: list[int] = []

    def timeout_after_output(**kwargs):
        dials.append(1)
        kwargs["on_text_delta"]("already wrote ")
        kwargs["on_text_delta"]("one file")
        raise OpenCodeTurnTimeout(
            "OpenCode assistant turn exceeded the 240-second wall-clock budget; "
            "event stream closed, interrupt accepted"
        )

    retries: list[str] = []
    worker_execute = _worker_runner(monkeypatch, retries)
    caplog.set_level(logging.INFO, logger="hermes.audit")
    with patch("app.execution.opencode_completion", side_effect=timeout_after_output):
        worker_execute(task_id)

    settled = _row(task_id)
    assert len(dials) == 1, "no second prompt submission, so the runtime replays no tool call"
    assert retries == []
    assert settled.status == "timed_out", settled.error
    assert settled.result["partial_output"] == "already wrote one file"
    assert settled.result["attempt"] == 1
    events = [getattr(record, "audit_event", "") for record in caplog.records]
    assert events.count("task_retry_suppressed_turn_timeout") == 1, events


def test_a_pre_submission_turn_timeout_is_not_retried_either(coding_runtime, monkeypatch):
    """No token, no side effect on the platform side -- and still no automatic re-dial."""
    api_key = "turn-budget-key-3"
    agent_id = _coding_agent(api_key, "Turn Budget Three", "tb-three", coding_runtime)
    task_id = _queue_coding_task(api_key, agent_id, "tb-three")

    dials: list[int] = []

    def timeout_before_prompt(**_kwargs):
        dials.append(1)
        raise OpenCodeTurnTimeout(
            "OpenCode assistant turn exceeded the 240-second wall-clock budget "
            "before the prompt was submitted"
        )

    retries: list[str] = []
    worker_execute = _worker_runner(monkeypatch, retries)
    with patch("app.execution.opencode_completion", side_effect=timeout_before_prompt):
        worker_execute(task_id)

    assert dials == [1]
    assert retries == [], "absence of a first token is not proof the vendor never saw the request"
    assert _row(task_id).status == "timed_out"


def test_a_stream_failure_still_retries_after_the_turn_budget_gate(coding_runtime, monkeypatch):
    """Control leg: the gate keys on the exception class, not on timeouts in general."""
    api_key = "turn-budget-key-4"
    agent_id = _coding_agent(api_key, "Turn Budget Four", "tb-four", coding_runtime)
    task_id = _queue_coding_task(api_key, agent_id, "tb-four")

    def stream_failure(**_kwargs):
        raise OpenCodeStreamFailure("OpenCode event stream ended before the response completed")

    retries: list[str] = []
    worker_execute = _worker_runner(monkeypatch, retries)
    with patch("app.execution.opencode_completion", side_effect=stream_failure), pytest.raises(Retry):
        worker_execute(task_id)

    assert retries == ["scheduled"], "a failure the budget ruling does not cover keeps its retry"
    assert _row(task_id).status == "running"


def test_a_retry_starts_its_own_transcript_instead_of_appending(coding_runtime):
    api_key = "turn-budget-key-5"
    agent_id = _coding_agent(api_key, "Turn Budget Five", "tb-five", coding_runtime)
    task_id = _queue_coding_task(api_key, agent_id, "tb-five")

    texts = iter(["first attempt text ", "second attempt text"])

    def timeout_after_output(**kwargs):
        kwargs["on_text_delta"](next(texts))
        raise OpenCodeTurnTimeout("OpenCode assistant turn exceeded the 240-second wall-clock budget")

    db = SessionLocal()
    try:
        from app.models import Agent

        task = db.query(Task).filter(Task.id == task_id).one()
        agent = db.query(Agent).filter(Agent.id == agent_id).one()
        with patch("app.execution.opencode_completion", side_effect=timeout_after_output):
            with pytest.raises(OpenCodeTurnTimeout):
                execute_task(db, task, agent, re_raise=True, attempt=1, terminal=False)
            first = db.query(Task).filter(Task.id == task_id).one()
            assert first.result["partial_output"] == "first attempt text "
            assert first.status == "running"
            with pytest.raises(OpenCodeTurnTimeout):
                execute_task(db, first, agent, re_raise=True, attempt=2, terminal=False)
        settled = db.query(Task).filter(Task.id == task_id).one()
        assert settled.result["partial_output"] == "second attempt text", (
            "the second attempt may not inherit the transcript the first one published"
        )
        assert settled.result["attempt"] == 2
    finally:
        db.close()
