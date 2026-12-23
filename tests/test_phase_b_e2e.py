"""Phase-B end-to-end chains: Agent → queued task → worker execution → terminal state.

Two things this file is deliberately built around:

* Vendor traffic never leaves the machine. The cases that run by default dial a
  ``127.0.0.1`` stand-in that is started per test on a free port and shut down after, so
  attribution, terminal state and the attempt ledger are produced by the real execution
  path rather than by a patched ``chat_completion``. The real-vendor variants stay skipped
  until the owner names both gates; skipping is the default and the reason spells out the
  two missing prerequisites (Token, egress).
* Every green case is paired with a shape that must go red: a vendor that answers 500, and a
  vendor whose port is closed. If the stub stopped mattering, the chain cases would fail.

The ``amd`` cases pin the free-line shape that the hand-run on 12-19 07:2x produced: a base
URL whose path carries a vendor-specific prefix (``/radeon/api/v1``), a model name with dots
and capitals, an upstream that echoes back a *different* model string than the one requested,
and the async dispatch that ends in the worker entry point.
"""

import hashlib
import json
import os
import socket
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import execution as execution_module
from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import ModelProvider, Task

ADMIN = {"Authorization": "Bearer change-me"}
TENANT_KEY = "phase-b-e2e-key-123456"
TENANT = {"Authorization": f"Bearer {TENANT_KEY}"}

# The stand-in answers 200 by default; flipping this is how the red side of the chain
# cases is reproduced (see the module docstring).
STUB_DEFAULT_MODE = "ok"

# Owner's standing rule: no test dials a real vendor. Both gates plus a non-placeholder
# token are required before the real chains run.
VENDOR_GATE = "HERMES_VENDOR_E2E"
EGRESS_GATE = "HERMES_VENDOR_E2E_EGRESS_CONFIRMED"
QWEN_TOKEN_ENV = "HERMES_E2E_QWEN_TOKEN"
OPENAI_TOKEN_ENV = "HERMES_E2E_OPENAI_TOKEN"
AMD_TOKEN_ENV = "HERMES_E2E_AMD_TOKEN"
# The keys deployed today are 33-character placeholders that start with "fake".
PLACEHOLDER_LENGTH = 33

# The free line verified by hand on 12-19 07:2x: host, path prefix, model, and the alias the
# upstream echoes back in place of the requested name.
AMD_PROVIDER_ID = "amd-tokenfactory"
AMD_HOST = "developer.amd.com.cn"
AMD_PATH_PREFIX = ("radeon", "api")
AMD_MODEL = "GLM-5.3-Flash"
AMD_ECHO_PREFIX = "self-dploy/"


# --------------------------------------------------------------------------- #
# Local vendor stand-in
# --------------------------------------------------------------------------- #


class StubVendor:
    """Answers ``POST /<prefix...>/v1/chat/completions`` the way an OpenAI-compatible vendor does."""

    def __init__(self) -> None:
        self.modes: dict[str, str] = {}
        self.calls: list[dict] = []
        self.echo_prefix = AMD_ECHO_PREFIX
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args) -> None:  # keep pytest capture clean
                return

            def _respond(self, status: int, payload: dict) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except json.JSONDecodeError:
                    self._respond(400, {"error": "bad json"})
                    return
                segments = [part for part in self.path.split("/") if part]
                slug = segments[0] if segments else ""
                outer.calls.append(
                    {
                        "slug": slug,
                        "path": self.path,
                        "model": body.get("model"),
                        "prompt": (body.get("messages") or [{}])[-1].get("content"),
                        "authorization": self.headers.get("Authorization"),
                    }
                )
                mode = outer.modes.get(slug, STUB_DEFAULT_MODE)
                if mode == "fail":
                    self._respond(500, {"error": f"{slug} vendor is unavailable"})
                    return
                echoed = body.get("model")
                if mode == "echo-alias":
                    echoed = f"{outer.echo_prefix}{echoed}"
                elif mode != "ok":
                    self._respond(502, {"error": f"{slug} unexpected stub mode {mode!r}"})
                    return
                self._respond(
                    200,
                    {
                        "model": echoed,
                        "choices": [{"message": {"content": f"stub answer from {slug}"}}],
                        "usage": {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8},
                    },
                )

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def base_url(self, slug: str) -> str:
        return f"http://127.0.0.1:{self.port}/{slug}/v1"

    def prefixed_base_url(self, *parts: str) -> str:
        """Endpoint whose path carries a vendor prefix, like the free line's ``/radeon/api/v1``.

        Modes and call records still key on the first segment, which is how the handler routes.
        """
        return f"http://127.0.0.1:{self.port}/{'/'.join(parts)}/v1"

    def dead_url(self) -> str:
        """Same host, a port nobody listens on: a connect error, not an HTTP status."""
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        dead_port = probe.getsockname()[1]
        probe.close()
        return f"http://127.0.0.1:{dead_port}/v1"

    def set_mode(self, slug: str, mode: str) -> None:
        self.modes[slug] = mode

    def calls_for(self, slug: str) -> list[dict]:
        return [call for call in self.calls if call["slug"] == slug]

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@dataclass
class Env:
    client: TestClient
    db: Session
    stub: StubVendor
    factory: sessionmaker


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated SQLite file plus a live stub, and the encryption key the vendor rows need."""
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'e2e.db'}")
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    stub = StubVendor()
    monkeypatch.setattr(settings, "model_credential_encryption_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings, "enforce_model_catalog", True)
    # The stub below is a live loopback server, so this suite is exactly the "deliberately
    # internal vendor" case MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS exists for. The refusal
    # itself is exercised in tests/test_api.py, which registers vendors on a host that
    # cannot resolve and therefore cannot reach a real vendor either.
    monkeypatch.setattr(settings, "model_provider_allow_private_networks", True)
    app.dependency_overrides[get_db] = lambda: session
    try:
        client = TestClient(app)
        created = client.post(
            "/v1/admin/tenants",
            headers=ADMIN,
            json={"name": "Phase B Tenant", "api_key": TENANT_KEY, "concurrency_limit": 20},
        )
        assert created.status_code == 201, created.text
        yield Env(client=client, db=session, stub=stub, factory=factory)
    finally:
        stub.stop()
        app.dependency_overrides.pop(get_db, None)
        session.close()
        engine.dispose()


def ensure_vendor_row(env: Env, provider_id: str) -> None:
    """The live registry carries one row per vendor (ledger §23.12.6 reads four), so the
    chains below run against real rows instead of a read-side built-in view."""
    if env.db.get(ModelProvider, provider_id) is None:
        env.db.add(ModelProvider(id=provider_id, name=provider_id,
                                 protocol="openai-chat-completions", enabled=True))
        env.db.commit()


def configure_vendor(env: Env, provider_id: str, slug: str, model_names: list[str], token: str,
                     base_url: str | None = None, **extra) -> dict:
    """Point a vendor row at an endpoint and a token that live on the row itself."""
    ensure_vendor_row(env, provider_id)
    payload = {"base_url": base_url or env.stub.base_url(slug), "models": model_names,
               "api_token": token, **extra}
    response = env.client.patch(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def add_vendor(env: Env, provider_id: str, slug: str, model_names: list[str], token: str,
               **extra) -> dict:
    """Create a self-defined vendor row; only rows that already exist may be a fallback."""
    response = env.client.post("/v1/admin/model-providers", headers=ADMIN,
                               json={"id": provider_id, "name": provider_id,
                                     "base_url": env.stub.base_url(slug), "models": model_names,
                                     "api_token": token, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def create_agent(env: Env, name: str, model_ref: str) -> str:
    response = env.client.post("/v1/agents", headers=TENANT,
                               json={"name": name, "system_prompt": "Be brief.", "model": model_ref,
                                     "memory_mode": "none"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def run_sync_task(env: Env, agent_id: str, prompt: str, key: str) -> dict:
    response = env.client.post(
        "/v1/tasks",
        headers={**TENANT, "Idempotency-Key": key},
        json={"agent_id": agent_id, "input": {"prompt": prompt}, "route": "assistant", "mode": "sync"},
    )
    assert response.status_code == 202, response.text
    return response.json()


def queue_task(env: Env, agent_id: str, prompt: str, key: str) -> dict:
    """Queue like production does: Celery dispatch is intercepted, the worker entry runs below."""
    from unittest.mock import patch

    with patch("app.routes.tasks.execute_task_by_id.apply_async") as apply_async:
        response = env.client.post(
            "/v1/tasks",
            headers={**TENANT, "Idempotency-Key": key},
            json={"agent_id": agent_id, "input": {"prompt": prompt}, "route": "assistant", "mode": "async"},
        )
    assert response.status_code == 202, response.text
    assert apply_async.call_count == 1
    return response.json()


def read_task(env: Env, task_id: str) -> Task:
    env.db.expire_all()
    return env.db.get(Task, task_id)


def provider_registry_state(env: Env) -> tuple[int, str]:
    """Row count plus a fingerprint over the credential column.

    Both halves matter for the N-6 invariant (a read path must not write the vendor
    registry): a self-healing write can leave the count alone while changing a row.
    """
    rows = env.db.query(ModelProvider).order_by(ModelProvider.id).all()
    digest = hashlib.sha256(
        "|".join(f"{row.id}:{row.api_key_encrypted or ''}" for row in rows).encode("utf-8")
    ).hexdigest()[:16]
    return len(rows), digest


# --------------------------------------------------------------------------- #
# Two chains over the local stand-in
# --------------------------------------------------------------------------- #


def test_qwen_vendor_chain_through_the_worker_entry_point(env: Env, monkeypatch):
    configure_vendor(env, "qwen", "qwen", ["qwen-max"], "stub-qwen-token")
    agent_id = create_agent(env, "Qwen Chain", "qwen/qwen-max")
    task = queue_task(env, agent_id, "Greet the platform in one line.", "chain-qwen")
    assert task["status"] == "queued"
    snapshot = task["config_snapshot"]
    assert snapshot["model_provider"] == "qwen" and snapshot["model"] == "qwen-max"
    assert "model_api_key_encrypted" not in snapshot

    # The worker-side entry: it opens its own session and re-reads the row by task id.
    monkeypatch.setattr(execution_module, "SessionLocal", env.factory)
    execution_module.execute_task_by_id(task["id"])

    done = read_task(env, task["id"])
    assert done.status == "succeeded", done.error
    assert done.progress == 100 and done.completed_at is not None
    result = done.result
    assert result["output"] == "stub answer from qwen"
    assert result["provider"] == "qwen"
    assert result["model"] == "qwen-max"
    assert result["execution_backend"] == "hermes"
    assert result["provider_attempts"] == [
        {"provider": "qwen", "model": "qwen-max", "outcome": "succeeded"}
    ]
    assert result["usage"]["total_tokens"] == 8

    # The stand-in really was dialled, with the token that lives on its own row.
    calls = env.stub.calls_for("qwen")
    assert len(calls) == 1, calls
    assert calls[0]["model"] == "qwen-max"
    assert calls[0]["path"] == "/qwen/v1/chat/completions"
    assert calls[0]["authorization"] == "Bearer stub-qwen-token"
    assert "Greet the platform" in calls[0]["prompt"]


def test_openai_vendor_chain_through_the_api_sync_path(env: Env):
    configure_vendor(env, "openai", "openai", ["gpt-4.1"], "stub-openai-token")
    agent_id = create_agent(env, "OpenAI Chain", "openai/gpt-4.1")

    task = run_sync_task(env, agent_id, "Summarise the platform in one line.", "chain-openai")

    assert task["status"] == "succeeded", task["error"]
    assert task["result"]["output"] == "stub answer from openai"
    assert task["result"]["provider"] == "openai"
    assert task["result"]["model"] == "gpt-4.1"
    assert [a["provider"] for a in task["result"]["provider_attempts"]] == ["openai"]
    assert read_task(env, task["id"]).status == "succeeded"
    calls = env.stub.calls_for("openai")
    assert len(calls) == 1 and calls[0]["model"] == "gpt-4.1"
    assert env.stub.calls_for("qwen") == []


# --------------------------------------------------------------------------- #
# The AMD free line: async dispatch, a prefixed endpoint, an aliased model echo
# --------------------------------------------------------------------------- #


def _amd_free_line(env: Env, token: str) -> str:
    """Point the free-line row at the stand-in and return an Agent bound to it.

    The shape is the one the hand-run recorded: a base URL under a vendor path prefix,
    a dotted/capitalised model name, and an upstream that echoes a different model string.
    """
    configure_vendor(env, AMD_PROVIDER_ID, AMD_PATH_PREFIX[0], [AMD_MODEL], token,
                     base_url=env.stub.prefixed_base_url(*AMD_PATH_PREFIX))
    env.stub.set_mode(AMD_PATH_PREFIX[0], "echo-alias")
    return create_agent(env, "AMD Free Line Chain", f"{AMD_PROVIDER_ID}/{AMD_MODEL}")


def test_amd_free_line_async_chain_through_the_worker_entry_point(env: Env, monkeypatch):
    agent_id = _amd_free_line(env, "stub-amd-token")
    before = provider_registry_state(env)

    task = queue_task(env, agent_id, "Reply with exactly one word: ping", "chain-amd")
    assert task["status"] == "queued"
    snapshot = task["config_snapshot"]
    assert snapshot["model_provider"] == AMD_PROVIDER_ID and snapshot["model"] == AMD_MODEL
    assert "model_api_key_encrypted" not in snapshot

    monkeypatch.setattr(execution_module, "SessionLocal", env.factory)
    execution_module.execute_task_by_id(task["id"])

    done = read_task(env, task["id"])
    assert done.status == "succeeded", done.error
    assert done.result["output"] == f"stub answer from {AMD_PATH_PREFIX[0]}"
    assert done.result["provider"] == AMD_PROVIDER_ID
    assert done.result["execution_backend"] == "hermes"
    # The answer carries the vendor's alias, so the ledger has to keep the requested name.
    assert done.result["model"] == f"{AMD_ECHO_PREFIX}{AMD_MODEL}"
    assert done.result["provider_attempts"] == [
        {"provider": AMD_PROVIDER_ID, "model": AMD_MODEL, "outcome": "succeeded"}
    ]
    assert done.result["usage"]["total_tokens"] == 8

    calls = env.stub.calls_for(AMD_PATH_PREFIX[0])
    assert len(calls) == 1, calls
    assert calls[0]["path"] == f"/{'/'.join(AMD_PATH_PREFIX)}/v1/chat/completions"
    assert calls[0]["model"] == AMD_MODEL
    assert calls[0]["authorization"] == "Bearer stub-amd-token"

    # N-6 on the write side of the chain: executing a task must not touch the registry.
    assert provider_registry_state(env) == before


def test_amd_free_line_async_chain_goes_red_when_the_vendor_answers_500(env: Env, monkeypatch):
    """The red half of the case above: same chain, the stand-in refusing instead of answering."""
    agent_id = _amd_free_line(env, "stub-amd-token")
    env.stub.set_mode(AMD_PATH_PREFIX[0], "fail")
    task = queue_task(env, agent_id, "Reply with exactly one word: ping", "chain-amd-red")

    monkeypatch.setattr(execution_module, "SessionLocal", env.factory)
    execution_module.execute_task_by_id(task["id"])

    done = read_task(env, task["id"])
    assert done.status == "failed"
    assert done.result is None or "output" not in done.result
    # The ledger summary rides on the error text; the failed attempt names the free line.
    assert f"{AMD_PROVIDER_ID}/{AMD_MODEL}=failed" in done.error
    assert "HTTP 500" in done.error
    assert len(env.stub.calls_for(AMD_PATH_PREFIX[0])) == 1


# --------------------------------------------------------------------------- #
# Degradation: the ledger records every attempt and its own outcome
# --------------------------------------------------------------------------- #


def test_first_vendor_500_switches_to_the_second_and_ledgers_both(env: Env):
    add_vendor(env, "e2esec", "sec", ["s1"], "stub-sec-token", default_model="s1")
    add_vendor(env, "e2epri", "pri", ["m1"], "stub-pri-token", fallback_providers=["e2esec"])

    env.stub.set_mode("pri", "fail")
    agent_id = create_agent(env, "Failover Chain", "e2epri/m1")
    task = run_sync_task(env, agent_id, "Answer once, briefly.", "chain-failover")

    assert task["status"] == "succeeded", task["error"]
    assert task["result"]["provider"] == "e2esec"
    assert task["result"]["output"] == "stub answer from sec"
    attempts = task["result"]["provider_attempts"]
    assert [attempt["provider"] for attempt in attempts] == ["e2epri", "e2esec"]
    assert [attempt["outcome"] for attempt in attempts] == ["failed", "succeeded"]
    assert attempts[0]["model"] == "m1" and "HTTP 500" in attempts[0]["detail"]
    assert attempts[1]["model"] == "s1"  # the switch remaps through the second row's default_model
    assert len(env.stub.calls_for("pri")) == 1 and len(env.stub.calls_for("sec")) == 1


def test_every_vendor_failing_leaves_the_task_failed_with_both_outcomes(env: Env):
    add_vendor(env, "e2esec", "sec", ["s1"], "stub-sec-token", default_model="s1")
    add_vendor(env, "e2epri", "pri", ["m1"], "stub-pri-token", fallback_providers=["e2esec"])
    env.stub.set_mode("pri", "fail")
    env.stub.set_mode("sec", "fail")

    agent_id = create_agent(env, "Dead Chain", "e2epri/m1")
    task = run_sync_task(env, agent_id, "Answer once, briefly.", "chain-dead")

    assert task["status"] == "failed"
    assert task["result"] is None or "output" not in task["result"]
    assert "All 2 provider attempt(s) failed" in task["error"]
    assert "e2epri/m1=failed" in task["error"] and "e2esec/s1=failed" in task["error"]
    assert len(env.stub.calls_for("pri")) == 1 and len(env.stub.calls_for("sec")) == 1


def test_unreachable_vendor_is_reported_as_a_connect_failure(env: Env):
    """The red half of the chain cases: with nothing listening, no answer can be claimed."""
    created = env.client.post("/v1/admin/model-providers", headers=ADMIN,
                              json={"id": "e2edead", "name": "E2E Unreachable",
                                    "base_url": env.stub.dead_url(), "models": ["m1"],
                                    "api_token": "stub-dead-token"})
    assert created.status_code == 201, created.text
    agent_id = create_agent(env, "Unreachable Chain", "e2edead/m1")
    task = run_sync_task(env, agent_id, "Answer once, briefly.", "chain-unreachable")

    assert task["status"] == "failed"
    assert "e2edead" in task["error"] and "request failed" in task["error"]
    assert env.stub.calls == []


def test_stub_mode_flip_decides_the_chain_outcome(env: Env):
    """Same test body, opposite stub mode: proves the answer really comes from the stand-in."""
    configure_vendor(env, "qwen", "qwen", ["qwen-max"], "stub-qwen-token")
    agent_id = create_agent(env, "Flip Chain", "qwen/qwen-max")

    ok = run_sync_task(env, agent_id, "Answer once, briefly.", "flip-ok")
    assert ok["status"] == "succeeded" and ok["result"]["provider"] == "qwen"

    env.stub.set_mode("qwen", "fail")
    broken = run_sync_task(env, agent_id, "Answer once, briefly.", "flip-fail")
    assert broken["status"] == "failed"
    assert "HTTP 500" in broken["error"]


# --------------------------------------------------------------------------- #
# Real vendor chains: skipped unless both owner gates and a real token are present
# --------------------------------------------------------------------------- #


def _skip_reasons(token_env: str, host: str, egress_note: str | None = None) -> list[str]:
    reasons: list[str] = []
    if os.environ.get(VENDOR_GATE) != "1":
        reasons.append(f"门未开：{VENDOR_GATE}!=1")
    token = (os.environ.get(token_env) or "").strip()
    if not token:
        reasons.append(f"缺 Token：{token_env} 未设置")
    elif len(token) == PLACEHOLDER_LENGTH or token.startswith("fake"):
        reasons.append(f"Token 是占位值：{token_env}（长度 {len(token)}，非现役厂商凭据）")
    if os.environ.get(EGRESS_GATE) != "1":
        reasons.append(egress_note or f"缺出网确认：{EGRESS_GATE}!=1（{host} 在本机 DNS 被污染，需业主点名）")
    return reasons


def _run_real_vendor_chain(env: Env, provider_id: str, host: str, model: str,
                           token_env: str) -> None:
    reasons = _skip_reasons(token_env, host)
    if reasons:
        pytest.skip(
            "真实厂商调用未执行（业主长期规则：测试不真打厂商）。缺少："
            + "；".join(reasons)
        )
    configure_vendor(env, provider_id, provider_id, [model], os.environ[token_env].strip(),
                     base_url=f"https://{host}/v1")
    agent_id = create_agent(env, f"Real {provider_id}", f"{provider_id}/{model}")
    task = run_sync_task(env, agent_id, "Reply with one short sentence.", f"real-{provider_id}")
    assert task["status"] == "succeeded", task["error"]
    assert task["result"]["output"].strip()
    assert task["result"]["provider"] == provider_id
    assert [a["outcome"] for a in task["result"]["provider_attempts"]] == ["succeeded"]


def test_real_qwen_vendor_chain(env: Env):
    _run_real_vendor_chain(env, "qwen", "dashscope.aliyuncs.com", "qwen-max", QWEN_TOKEN_ENV)


def test_real_openai_vendor_chain(env: Env):
    _run_real_vendor_chain(env, "openai", "api.openai.com", "gpt-4.1", OPENAI_TOKEN_ENV)


def test_real_amd_free_line_async_chain(env: Env, monkeypatch):
    """The hand-run 12-19 07:2x chain as a case: async dispatch, worker entry, real host.

    Skipped by default like the other real-vendor nodes. The free line resolves from this
    machine, so the missing item is the owner's egress gate plus the credential, which is
    deployed rather than committed.
    """
    reasons = _skip_reasons(
        AMD_TOKEN_ENV,
        AMD_HOST,
        egress_note=f"缺出网确认：{EGRESS_GATE}!=1（{AMD_HOST} 本机可解析，12-19 07:2x 人工拨通过一次，"
        f"仓内自动化仍需业主点名）",
    )
    if reasons:
        pytest.skip(
            "真实厂商调用未执行（业主长期规则：测试不真打厂商）。缺少："
            + "；".join(reasons)
        )

    configure_vendor(env, AMD_PROVIDER_ID, AMD_PATH_PREFIX[0], [AMD_MODEL],
                     os.environ[AMD_TOKEN_ENV].strip(),
                     base_url=f"https://{AMD_HOST}/{'/'.join(AMD_PATH_PREFIX)}/v1")
    agent_id = create_agent(env, "Real AMD Chain", f"{AMD_PROVIDER_ID}/{AMD_MODEL}")
    task = queue_task(env, agent_id, "Reply with exactly one word: ping", "real-amd")
    assert task["status"] == "queued"

    monkeypatch.setattr(execution_module, "SessionLocal", env.factory)
    execution_module.execute_task_by_id(task["id"])

    done = read_task(env, task["id"])
    assert done.status == "succeeded", done.error
    assert done.result["output"].strip()
    assert done.result["provider"] == AMD_PROVIDER_ID
    # The ledger names the requested model even though the upstream answers with its own alias.
    assert [attempt["model"] for attempt in done.result["provider_attempts"]] == [AMD_MODEL]
    assert [attempt["outcome"] for attempt in done.result["provider_attempts"]] == ["succeeded"]
