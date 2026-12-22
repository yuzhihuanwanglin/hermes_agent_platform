import asyncio
import json
import logging
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy.orm import object_session

from app.config import settings
from app.credentials import encrypt_credential
from app.database import SessionLocal
from app.models import Agent, ModelProvider, Tenant
from app.providers import (
    DEFAULT_PROTOCOL,
    SPEND_UNKNOWN,
    ModelProviderError,
    ProviderCredentials,
    attempt_chain,
    chat_completion,
    chat_completion_stream,
    chat_completion_stream_with_failover,
    chat_completion_with_failover,
    create_embedding,
    credentials_for_row,
    embedding_credentials,
    provider_credentials,
    require_capability,
    resolve_provider,
    row_capabilities,
    supported_protocols,
)


@pytest.fixture(autouse=True)
def _vendor_stubs_stay_diallable(monkeypatch):
    """The dial-time screen has its own cases; here the transport doubles must stay in charge.

    Every stub vendor in this file is deliberately a loopback listener or a reserved hostname,
    which the screen refuses before a byte leaves. Opening the escape switch keeps the doubles
    authoritative without touching the two cases that grade the switch itself.
    """

    monkeypatch.setattr(settings, "model_provider_allow_private_networks", True)


def test_chat_completion_calls_openai_compatible_api(monkeypatch):
    monkeypatch.setattr("app.providers.settings.openai_api_key", "test-key")
    monkeypatch.setattr("app.providers.settings.openai_api_base", "https://models.example/v1")

    provider_response = httpx.Response(
        200,
        json={
            "model": "test-model",
            "choices": [{"message": {"content": "Hello from model"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
        },
        request=httpx.Request("POST", "https://models.example/v1/chat/completions"),
    )

    with patch("app.providers.httpx.Client.send", return_value=provider_response) as send:
        result = chat_completion(
            model="test-model",
            prompt="Say hello",
            system_prompt="Be concise",
            parameters={
                "temperature": 0.2,
                "reasoning_effort": "max",
                "model": "override",
                "messages": [],
            },
            context=[{"role": "assistant", "content": "Remember this"}],
        )

    assert result["output"] == "Hello from model"
    assert result["usage"]["total_tokens"] == 7
    payload = json.loads(send.call_args.args[0].content)
    assert payload["model"] == "test-model"
    assert payload["messages"][-1]["content"] == "Say hello"
    assert payload["temperature"] == 0.2
    assert payload["reasoning_effort"] == "max"


def test_chat_completion_uses_selected_agent_provider_credentials(monkeypatch):
    provider_response = httpx.Response(
        200,
        json={
            "model": "qwen-plus",
            "choices": [{"message": {"content": "Hello from Qwen"}}],
            "usage": {},
        },
        request=httpx.Request(
            "POST",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        ),
    )
    credentials = ProviderCredentials(
        api_base="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key="agent-private-token",
    )

    with patch("app.providers.httpx.Client.send", return_value=provider_response) as send:
        result = chat_completion(
            model="qwen-plus",
            prompt="Say hello",
            credentials=credentials,
        )

    assert result["output"] == "Hello from Qwen"
    sent = send.call_args.args[0]
    assert str(sent.url) == ("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
    assert sent.headers["Authorization"] == "Bearer agent-private-token"


def test_create_embedding_calls_openai_compatible_api(monkeypatch):
    monkeypatch.setattr("app.providers.settings.openai_api_key", "test-key")
    monkeypatch.setattr("app.providers.settings.openai_api_base", "https://models.example/v1")
    monkeypatch.setattr("app.providers.settings.embedding_model", "embedding-model")
    vector = [0.25] * 1536
    provider_response = httpx.Response(
        200,
        json={"data": [{"embedding": vector}]},
        request=httpx.Request("POST", "https://models.example/v1/embeddings"),
    )

    with patch("app.providers.httpx.Client.send", return_value=provider_response) as send:
        result = create_embedding("A stable user preference")

    assert result == vector
    assert json.loads(send.call_args.args[0].content) == {
        "model": "embedding-model",
        "input": "A stable user preference",
        "dimensions": 1536,
    }


def test_streaming_provider_error_reads_unconsumed_response_body(monkeypatch):
    from httpx import AsyncClient

    monkeypatch.setattr("app.providers.settings.model_request_timeout_seconds", 5)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            503,
            text="provider unavailable",
            request=request,
        )
    )

    async def consume():
        return [
            chunk
            async for chunk in chat_completion_stream(
                model="test-model",
                prompt="hello",
                credentials=ProviderCredentials(
                    "https://models.example/v1",
                    "test-key",
                ),
            )
        ]

    with patch(
        "app.providers.httpx.AsyncClient",
        side_effect=lambda **kwargs: AsyncClient(transport=transport, **kwargs),
    ):
        with pytest.raises(ModelProviderError, match="503: provider unavailable"):
            asyncio.run(consume())


_SSE_BODY = (
    'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
    'data: {"choices":[{"delta":{"content":" world"}}]}\n\n'
)


def _collect_stream(body: str) -> list[str]:
    from httpx import AsyncClient

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            text=body,
            request=request,
            headers={"content-type": "text/event-stream"},
        )
    )

    async def consume():
        return [
            chunk
            async for chunk in chat_completion_stream(
                model="test-model",
                prompt="hello",
                credentials=ProviderCredentials(
                    "https://models.example/v1",
                    "test-key",
                ),
            )
        ]

    with patch(
        "app.providers.httpx.AsyncClient",
        side_effect=lambda **kwargs: AsyncClient(transport=transport, **kwargs),
    ):
        return asyncio.run(consume())


def test_stream_terminated_by_done_sentinel_yields_every_chunk():
    assert _collect_stream(_SSE_BODY + "data: [DONE]\n\n") == ["Hello", " world"]


def test_stream_closed_without_done_sentinel_is_reported_as_truncated():
    with pytest.raises(ModelProviderError, match="truncated"):
        _collect_stream(_SSE_BODY)


# --------------------------------------------------------------------------- #
# Multi-vendor contract: the model_providers row is the source of the endpoint,
# token, chain order and model mapping; the ledger and the answering vendor stay
# observable. Every request below is pinned to 127.0.0.1 so nothing can reach a
# real vendor even if the patch is removed.
# --------------------------------------------------------------------------- #

TEST_VENDOR = "mvtest_"


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(
        settings, "model_credential_encryption_key", Fernet.generate_key().decode("ascii")
    )
    session = SessionLocal()
    try:
        yield session
    finally:
        for row in session.query(ModelProvider).filter(ModelProvider.id.like(f"{TEST_VENDOR}%")).all():
            session.delete(row)
        for row in session.query(Agent).filter(Agent.name.like(f"{TEST_VENDOR}%")).all():
            session.delete(row)
        for row in session.query(Tenant).filter(Tenant.name.like(f"{TEST_VENDOR}%")).all():
            session.delete(row)
        session.commit()
        session.close()


def _vendor(db, provider_id, **fields):
    fields.setdefault("base_url", f"http://127.0.0.1:9/{provider_id}/v1")
    fields.setdefault("enabled", True)
    row = ModelProvider(id=provider_id, name=provider_id, **fields)
    db.add(row)
    db.commit()
    return row


def _agent(db, name, provider_id, token=None, model="m1"):
    tenant = Tenant(name=name, api_key=f"{name}-api-key")
    db.add(tenant)
    db.commit()
    agent = Agent(
        tenant_id=tenant.id,
        name=name,
        model=model,
        model_provider=provider_id,
        model_api_key_encrypted=encrypt_credential(token) if token else None,
        memory_mode="none",
    )
    db.add(agent)
    db.commit()
    return agent


def _primary(provider_id, fallback_ids=(), **fields):
    return ProviderCredentials(
        api_base=f"http://127.0.0.1:9/{provider_id}/v1",
        api_key="primary-token",
        provider_id=provider_id,
        fallback_ids=tuple(fallback_ids),
        **fields,
    )


def _answer(model, text):
    return httpx.Response(
        200,
        json={"model": model, "choices": [{"message": {"content": text}}], "usage": {"total_tokens": 2}},
        request=httpx.Request("POST", "http://127.0.0.1:9/v1/chat/completions"),
    )


def _refusal():
    return httpx.Response(
        500,
        text="vendor is down",
        request=httpx.Request("POST", "http://127.0.0.1:9/v1/chat/completions"),
    )


def test_provider_row_is_the_source_of_endpoint_token_and_chain(db):
    _vendor(db, f"{TEST_VENDOR}tgt")
    row = _vendor(
        db,
        f"{TEST_VENDOR}src",
        api_key_encrypted=encrypt_credential("row-token"),
        models=["m1"],
        fallback_providers=[f"{TEST_VENDOR}src", f"{TEST_VENDOR}tgt"],
        runtime_provider_ref="oc-bridge",
        reasoning_model_pattern=r"^r-",
    )
    credentials = credentials_for_row(db, row)
    assert credentials.api_base == f"http://127.0.0.1:9/{TEST_VENDOR}src/v1"
    assert credentials.api_key == "row-token"
    assert credentials.provider_id == f"{TEST_VENDOR}src"
    assert credentials.provider == f"{TEST_VENDOR}src"
    assert credentials.protocol == DEFAULT_PROTOCOL
    assert credentials.fallback_ids == (f"{TEST_VENDOR}src", f"{TEST_VENDOR}tgt")
    assert credentials.runtime_provider_ref == "oc-bridge"
    assert credentials.agent_key_encrypted is None


def test_builtin_provider_resolves_without_writing_a_registry_row(db):
    """N-6: reading the registry answers a built-in from a transient view and persists nothing.

    The row-less built-in used to be inserted here on first read, so a query endpoint silently
    modified production data. Reading must leave the table untouched; only an explicit admin
    write materialises the row.
    """
    rows_before = db.query(ModelProvider).count()
    assert db.query(ModelProvider).filter(ModelProvider.id == "deepseek").count() == 0

    row = resolve_provider(db, "deepseek")
    assert row.id == "deepseek"
    assert row.base_url == "https://api.deepseek.com/v1"
    assert row.models == ["deepseek-chat", "deepseek-reasoner"]
    assert object_session(row) is None

    db.flush()
    db.commit()
    assert db.query(ModelProvider).count() == rows_before
    assert db.query(ModelProvider).filter(ModelProvider.id == "deepseek").count() == 0


def test_unknown_and_empty_provider_ids_name_the_registry_they_missed(db):
    with pytest.raises(ModelProviderError, match="is not a row in model_providers"):
        resolve_provider(db, f"{TEST_VENDOR}ghost")
    with pytest.raises(ModelProviderError, match="Provider identifier is empty"):
        resolve_provider(db, "   ")


def test_disabled_vendor_and_unregistered_protocol_are_refused_before_dialling(db):
    disabled = _vendor(db, f"{TEST_VENDOR}dis", enabled=False)
    with pytest.raises(ModelProviderError, match="is disabled"):
        credentials_for_row(db, disabled)
    unknown_protocol = _vendor(db, f"{TEST_VENDOR}pro", protocol="gemini-generate-content")
    with pytest.raises(
        ModelProviderError,
        match=f"declares protocol 'gemini-generate-content'.*{DEFAULT_PROTOCOL}",
    ):
        credentials_for_row(db, unknown_protocol)


def test_missing_endpoint_and_missing_token_name_their_own_columns(db):
    no_endpoint = _vendor(db, f"{TEST_VENDOR}nourl", base_url=None, api_key_encrypted=encrypt_credential("t"))
    with pytest.raises(ModelProviderError, match="has no base_url"):
        credentials_for_row(db, no_endpoint)
    no_token = _vendor(db, f"{TEST_VENDOR}notok")
    with pytest.raises(ModelProviderError, match=r"agents\.model_api_key_encrypted.*model_providers\.api_key_encrypted"):
        credentials_for_row(db, no_token)


def test_attempt_chain_keeps_row_order_and_remaps_the_model_per_vendor(db):
    _vendor(db, f"{TEST_VENDOR}same", models=["m1"], api_key_encrypted=encrypt_credential("same-token"))
    _vendor(db, f"{TEST_VENDOR}other", models=["m2"], default_model="m2", api_key_encrypted=encrypt_credential("other-token"))
    chain = attempt_chain(
        db,
        _primary(f"{TEST_VENDOR}head", [f"{TEST_VENDOR}head", f"{TEST_VENDOR}same", f"{TEST_VENDOR}other"]),
        "m1",
    )
    assert [(attempt.provider_id, attempt.model, attempt.outcome) for attempt in chain] == [
        (f"{TEST_VENDOR}head", "m1", "pending"),
        (f"{TEST_VENDOR}same", "m1", "pending"),
        (f"{TEST_VENDOR}other", "m2", "pending"),
    ]


def test_unusable_fallbacks_are_recorded_as_skipped_with_a_reason(db):
    _vendor(db, f"{TEST_VENDOR}off", enabled=False)
    _vendor(db, f"{TEST_VENDOR}nomap", models=["unrelated"])
    _vendor(db, f"{TEST_VENDOR}notoken", models=["m1"])
    chain = attempt_chain(
        db,
        _primary(
            f"{TEST_VENDOR}head2",
            [f"{TEST_VENDOR}off", f"{TEST_VENDOR}nomap", f"{TEST_VENDOR}notoken", f"{TEST_VENDOR}ghost"],
        ),
        "m1",
    )
    reasons = {attempt.provider_id: attempt.detail for attempt in chain}
    assert reasons[f"{TEST_VENDOR}head2"] is None
    assert "is disabled" in reasons[f"{TEST_VENDOR}off"]
    assert "no model mapping exists" in reasons[f"{TEST_VENDOR}nomap"]
    assert "neither the Agent token" in reasons[f"{TEST_VENDOR}notoken"]
    assert "is not a row in model_providers" in reasons[f"{TEST_VENDOR}ghost"]
    assert [attempt.outcome for attempt in chain] == ["pending"] + ["skipped"] * 4


def test_routing_rule_provider_outranks_the_agents_own_choice(db):
    _vendor(db, f"{TEST_VENDOR}own", models=["m1"])
    _vendor(db, f"{TEST_VENDOR}rule", models=["m1"], api_key_encrypted=encrypt_credential("rule-token"))
    agent = _agent(db, f"{TEST_VENDOR}agent-a", f"{TEST_VENDOR}own", token="agent-token")
    credentials = provider_credentials(db, agent, None, f"{TEST_VENDOR}rule")
    assert credentials.provider_id == f"{TEST_VENDOR}rule"
    assert credentials.api_key == "rule-token"
    # The Agent blob travels with the credentials but stays bound to its own vendor.
    assert credentials.agent_provider_id == f"{TEST_VENDOR}own"
    assert credentials.agent_key_encrypted == agent.model_api_key_encrypted


def test_chain_back_to_the_agents_vendor_spends_only_the_agents_token(db):
    _vendor(db, f"{TEST_VENDOR}loop", models=["m1"])
    _vendor(db, f"{TEST_VENDOR}stranger", models=["m1"], api_key_encrypted=encrypt_credential("stranger-token"))
    agent = _agent(db, f"{TEST_VENDOR}agent-b", f"{TEST_VENDOR}loop", token="agent-token")
    _vendor(db, f"{TEST_VENDOR}entry", models=["m1"], api_key_encrypted=encrypt_credential("entry-token"),
            fallback_providers=[f"{TEST_VENDOR}loop", f"{TEST_VENDOR}stranger"])
    credentials = provider_credentials(db, agent, None, f"{TEST_VENDOR}entry")
    chain = attempt_chain(db, credentials, "m1")
    keys = {attempt.provider_id: attempt.credentials.api_key for attempt in chain}
    assert keys == {
        f"{TEST_VENDOR}entry": "entry-token",
        f"{TEST_VENDOR}loop": "agent-token",
        f"{TEST_VENDOR}stranger": "stranger-token",
    }


def test_failover_result_is_attributed_to_the_vendor_that_answered(db, caplog):
    _vendor(db, f"{TEST_VENDOR}fast", models=["m2"], default_model="m2", api_key_encrypted=encrypt_credential("fast-token"))
    slow = _vendor(db, f"{TEST_VENDOR}slow", models=["m1"], api_key_encrypted=encrypt_credential("slow-token"),
                   fallback_providers=[f"{TEST_VENDOR}fast"])
    credentials = credentials_for_row(db, slow)
    chain = attempt_chain(db, credentials, "m1")
    called = []

    def fake_send(request, **kwargs):
        called.append(str(request.url))
        return (
            _refusal() if f"{TEST_VENDOR}slow" in str(request.url) else _answer("m2", "answered by the fallback")
        )

    caplog.set_level(logging.INFO, logger="hermes.audit")
    with patch("app.providers.httpx.Client.send", side_effect=fake_send):
        result, ledger = chat_completion_with_failover(db, chain, prompt="hello")

    assert result["output"] == "answered by the fallback"
    assert result["provider"] == f"{TEST_VENDOR}fast"
    assert ledger.as_dict() == [
        {
            "provider": f"{TEST_VENDOR}slow",
            "model": "m1",
            "outcome": "failed",
            "detail": f"Model provider '{TEST_VENDOR}slow' returned HTTP 500: vendor is down",
        },
        {"provider": f"{TEST_VENDOR}fast", "model": "m2", "outcome": "succeeded"},
    ]
    assert result["provider_attempts"] == ledger.as_dict()
    assert called[0].startswith(f"http://127.0.0.1:9/{TEST_VENDOR}slow/v1")
    switch = [record for record in caplog.records if getattr(record, "audit_event", "") == "model_provider_failover"]
    assert [(record.from_provider, record.to_provider) for record in switch] == [
        (f"{TEST_VENDOR}slow", f"{TEST_VENDOR}fast")
    ]


def test_every_attempt_failing_reports_each_attempt_once(db):
    _vendor(db, f"{TEST_VENDOR}p2", models=["m1"], api_key_encrypted=encrypt_credential("t2"))
    first = _vendor(db, f"{TEST_VENDOR}p1", models=["m1"], api_key_encrypted=encrypt_credential("t1"),
                    fallback_providers=[f"{TEST_VENDOR}p2"])
    chain = attempt_chain(db, credentials_for_row(db, first), "m1")
    with patch("app.providers.httpx.Client.send", return_value=_refusal()) as send:
        with pytest.raises(ModelProviderError) as excinfo:
            chat_completion_with_failover(db, chain, prompt="hello")
    message = str(excinfo.value)
    assert "All 2 provider attempt(s) failed" in message
    assert f"{TEST_VENDOR}p1/m1=failed" in message
    assert f"{TEST_VENDOR}p2/m1=failed" in message
    assert send.call_count == 2


def test_vendor_without_a_token_is_never_dialled(db):
    _vendor(db, f"{TEST_VENDOR}nokey", models=["m1"])
    dialled = _vendor(db, f"{TEST_VENDOR}dial", models=["m1"], api_key_encrypted=encrypt_credential("t"),
                      fallback_providers=[f"{TEST_VENDOR}nokey"])
    chain = attempt_chain(db, credentials_for_row(db, dialled), "m1")
    with patch("app.providers.httpx.Client.send", return_value=_refusal()) as send:
        with pytest.raises(ModelProviderError, match="All 1 provider attempt"):
            chat_completion_with_failover(db, chain, prompt="hello")
    assert send.call_count == 1


def test_stream_switches_vendors_only_before_the_first_chunk(db):
    _vendor(db, f"{TEST_VENDOR}s2", models=["m1"], api_key_encrypted=encrypt_credential("s2-token"))
    failing = _vendor(db, f"{TEST_VENDOR}s1", models=["m1"], api_key_encrypted=encrypt_credential("s1-token"),
                      fallback_providers=[f"{TEST_VENDOR}s2"])
    chain = attempt_chain(db, credentials_for_row(db, failing), "m1")
    from httpx import AsyncClient

    def handler(request):
        if f"{TEST_VENDOR}s1" in str(request.url):
            return httpx.Response(503, text="stream unavailable", request=request)
        return httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"content":"from s2"}}]}\n\ndata: [DONE]\n\n',
            request=request,
            headers={"content-type": "text/event-stream"},
        )

    transport = httpx.MockTransport(handler)
    chunks = []

    async def consume():
        async for chunk in chat_completion_stream_with_failover(db, chain, prompt="hello"):
            chunks.append(chunk)

    with patch("app.providers.httpx.AsyncClient", side_effect=lambda **kwargs: AsyncClient(transport=transport, **kwargs)):
        asyncio.run(consume())

    assert chunks == ["from s2"]
    assert [(attempt.provider_id, attempt.outcome) for attempt in chain] == [
        (f"{TEST_VENDOR}s1", "failed"),
        (f"{TEST_VENDOR}s2", "succeeded"),
    ]


def test_stream_keeps_the_partial_answer_and_refuses_a_switch_after_the_first_chunk(db):
    _vendor(db, f"{TEST_VENDOR}t2", models=["m1"], api_key_encrypted=encrypt_credential("t2-token"))
    truncated = _vendor(db, f"{TEST_VENDOR}t1", models=["m1"], api_key_encrypted=encrypt_credential("t1-token"),
                        fallback_providers=[f"{TEST_VENDOR}t2"])
    chain = attempt_chain(db, credentials_for_row(db, truncated), "m1")
    from httpx import AsyncClient

    def handler(request):
        body = 'data: {"choices":[{"delta":{"content":"half an answer"}}]}\n\n' if f"{TEST_VENDOR}t1" in str(request.url) else (
            'data: {"choices":[{"delta":{"content":"should not appear"}}]}\n\ndata: [DONE]\n\n'
        )
        return httpx.Response(200, text=body, request=request, headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(handler)
    chunks = []

    async def consume():
        async for chunk in chat_completion_stream_with_failover(db, chain, prompt="hello"):
            chunks.append(chunk)

    with patch("app.providers.httpx.AsyncClient", side_effect=lambda **kwargs: AsyncClient(transport=transport, **kwargs)):
        with pytest.raises(ModelProviderError, match="output was already streamed so no switch is possible"):
            asyncio.run(consume())

    assert chunks == ["half an answer"]
    assert chain[1].outcome == "pending"


# --------------------------------------------------------------------------- #
# Second wire protocol: the Messages shape. The stub is a real loopback HTTP
# server, so what the adapter put on the wire (header names, the top-level
# system field, the endpoint path) is read back rather than asserted against a
# patch. Nothing here can reach a vendor: every base_url is 127.0.0.1.
# --------------------------------------------------------------------------- #

MESSAGES_PROTOCOL = "anthropic-messages"
# Hardcoded on purpose: it is not read from app.providers, so a product-side change to the
# constant turns this red instead of silently following along.
MESSAGES_VERSION_HEADER = "2026-10-21"


class _LoopbackVendor:
    """Records every request it receives and answers from a fixed payload or SSE body."""

    def __init__(self, responder):
        self.requests: list[dict] = []
        self._responder = responder
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length)
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except json.JSONDecodeError:
                    body = {"unparsed": raw.decode("utf-8", "replace")}
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {name.lower(): value for name, value in self.headers.items()},
                        "body": body,
                    }
                )
                status, payload, content_type = outer._responder(self.path, body)
                data = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

        self._server = Server(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[0], self._server.server_address[1]
        return f"http://{host}:{port}"

    @property
    def path(self) -> str:
        return self.requests[-1]["path"]

    @property
    def headers(self) -> dict:
        return self.requests[-1]["headers"]

    @property
    def body(self) -> dict:
        return self.requests[-1]["body"]

    def close(self):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


@pytest.fixture
def vendor_stub():
    built: list[_LoopbackVendor] = []

    def make(responder):
        stub = _LoopbackVendor(responder)
        built.append(stub)
        return stub

    yield make
    for stub in built:
        stub.close()


def _json_reply(payload, status=200):
    return lambda path, body: (status, payload, "application/json")


def _sse_reply(events, status=200):
    body = "".join(f"event: {name}\ndata: {json.dumps(payload)}\n\n" for name, payload in events)
    return lambda path, request: (status, body, "text/event-stream")


def _messages_row(db, stub, provider_id, **fields):
    fields.setdefault("api_key_encrypted", encrypt_credential("row-token-0f1e"))
    fields.setdefault("capabilities", ["chat"])
    row = _vendor(db, provider_id, protocol=MESSAGES_PROTOCOL, base_url=stub.base_url, **fields)
    return row, credentials_for_row(db, row)


def _read_stream(credentials, model="claude-sonnet-x"):
    async def consume():
        return [
            chunk
            async for chunk in chat_completion_stream(
                model=model,
                prompt="hello",
                system_prompt="Be terse",
                credentials=credentials,
            )
        ]

    return asyncio.run(consume())


def test_protocol_directory_is_derived_from_the_registry_not_a_hardcoded_list():
    assert supported_protocols() == ("anthropic-messages", "openai-chat-completions")
    from app.routes.providers import read_protocols

    # require_admin only reads the request through app.throttle.client_address, so a bare
    # headers/client stand-in is what the endpoint actually needs here.
    directory = read_protocols(
        SimpleNamespace(headers={}, client=None), authorization="Bearer change-me"
    )
    assert directory == {
        "protocols": ["anthropic-messages", "openai-chat-completions"],
        "default": "openai-chat-completions",
    }


def test_messages_row_dials_the_messages_endpoint_with_its_own_headers_and_body(vendor_stub, db):
    stub = vendor_stub(_json_reply({"role": "assistant", "model": "claude-sonnet-x", "content": [
        {"type": "text", "text": "Hello "}, {"type": "text", "text": "from Messages"}
    ], "usage": {"input_tokens": 11, "output_tokens": 5}}))
    row, credentials = _messages_row(db, stub, f"{TEST_VENDOR}msg", models=["claude-sonnet-x"])
    assert credentials.protocol == MESSAGES_PROTOCOL
    assert credentials.capabilities == ("chat",)

    result = chat_completion(
        model="claude-sonnet-x",
        prompt="Say hello",
        system_prompt="Be terse",
        parameters={"temperature": 0.3, "max_tokens": 64, "model": "override"},
        context=[{"role": "assistant", "content": "Earlier turn"}, {"role": "system", "content": "Extra rule"}],
        credentials=credentials,
    )

    assert result["output"] == "Hello from Messages"
    assert result["provider"] == f"{TEST_VENDOR}msg"
    assert result["protocol"] == MESSAGES_PROTOCOL
    assert stub.path == "/v1/messages"
    assert stub.headers["x-api-key"] == "row-token-0f1e"
    assert stub.headers["anthropic-version"] == MESSAGES_VERSION_HEADER
    assert "authorization" not in stub.headers
    assert stub.headers["content-type"] == "application/json"
    # The system prompt is a top-level field, so no message may carry that role.
    assert stub.body["system"] == "Be terse\n\nExtra rule"
    assert [entry["role"] for entry in stub.body["messages"]] == ["assistant", "user"]
    assert stub.body["messages"][-1] == {"role": "user", "content": "Say hello"}
    assert stub.body["max_tokens"] == 64
    assert stub.body["model"] == "claude-sonnet-x"
    assert stub.body["temperature"] == 0.3
    assert all(entry["role"] != "system" for entry in stub.body["messages"])


def test_messages_adapter_supplies_max_tokens_when_the_caller_gives_none(vendor_stub, db):
    stub = vendor_stub(_json_reply({"content": [{"type": "text", "text": "bounded"}], "usage": {}}))
    _, credentials = _messages_row(db, stub, f"{TEST_VENDOR}bound", models=["claude-sonnet-x"])

    result = chat_completion(model="claude-sonnet-x", prompt="hello", credentials=credentials)

    assert result["output"] == "bounded"
    assert stub.body["max_tokens"] == 4096


def test_messages_http_error_and_missing_text_block_are_both_refused(vendor_stub, db):
    failing = vendor_stub(_json_reply({"error": {"message": "overloaded"}}, status=429))
    _, failing_credentials = _messages_row(db, failing, f"{TEST_VENDOR}429")
    with pytest.raises(ModelProviderError, match="returned HTTP 429"):
        chat_completion(model="claude-sonnet-x", prompt="hello", credentials=failing_credentials)
    assert failing.path == "/v1/messages"

    no_text = vendor_stub(_json_reply({"content": [{"type": "thinking", "thinking": "hmm"}]}))
    _, no_text_credentials = _messages_row(db, no_text, f"{TEST_VENDOR}none")
    with pytest.raises(ModelProviderError, match=f"{TEST_VENDOR}none.*no text content blocks"):
        chat_completion(model="claude-sonnet-x", prompt="hello", credentials=no_text_credentials)


def test_messages_stream_yields_text_deltas_only_and_refuses_a_truncated_body(vendor_stub, db):
    good = vendor_stub(_sse_reply([
        ("message_start", {"type": "message_start", "message": {"id": "msg_1"}}),
        ("content_block_start", {"index": 0, "content_block": {"type": "thinking"}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "thinking_delta", "thinking": "scratchpad",
                                                        "text": "reasoning-scratchpad"}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": "Hello"}}),
        ("content_block_delta", {"index": 1, "delta": {"type": "signature_delta", "text": "sig"}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": " there"}}),
        ("message_delta", {"delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 9}}),
        ("message_stop", {"type": "message_stop"}),
    ]))
    _, credentials = _messages_row(db, good, f"{TEST_VENDOR}str", models=["claude-sonnet-x"])
    assert _read_stream(credentials) == ["Hello", " there"]
    assert good.body["stream"] is True
    assert good.body["max_tokens"] == 4096

    cut = vendor_stub(_sse_reply([
        ("message_start", {"type": "message_start"}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": "half"}}),
    ]))
    _, cut_credentials = _messages_row(db, cut, f"{TEST_VENDOR}cut", models=["claude-sonnet-x"])
    with pytest.raises(ModelProviderError, match="message_stop.*truncated"):
        _read_stream(cut_credentials)


def test_messages_stream_error_event_names_the_vendor_and_the_protocol(vendor_stub, db):
    stub = vendor_stub(_sse_reply([
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": "partial"}}),
        ("error", {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}),
        ("message_stop", {"type": "message_stop"}),
    ]))
    _, credentials = _messages_row(db, stub, f"{TEST_VENDOR}err", models=["claude-sonnet-x"])
    with pytest.raises(ModelProviderError) as excinfo:
        _read_stream(credentials)
    message = str(excinfo.value)
    assert f"{TEST_VENDOR}err" in message
    assert MESSAGES_PROTOCOL in message
    assert "overloaded_error" in message


def test_messages_usage_is_mapped_onto_the_keys_the_platform_books(vendor_stub, db):
    stub = vendor_stub(_json_reply({
        "content": [{"type": "text", "text": "counted"}],
        "usage": {"input_tokens": 1200, "output_tokens": 340, "cache_read_input_tokens": 7},
    }))
    _, credentials = _messages_row(db, stub, f"{TEST_VENDOR}use", models=["claude-sonnet-x"])

    result = chat_completion(model="claude-sonnet-x", prompt="hello", credentials=credentials)

    assert result["usage"] == {"prompt_tokens": 1200, "completion_tokens": 340, "total_tokens": 1540}


def test_messages_vendor_refuses_embeddings_and_names_the_row_and_the_keys(vendor_stub, db):
    stub = vendor_stub(_json_reply({"data": [{"embedding": [0.0] * 1536}]}))
    row, credentials = _messages_row(
        db, stub, f"{TEST_VENDOR}noembed", models=["claude-sonnet-x"], capabilities=["chat", "embedding"]
    )
    with pytest.raises(ModelProviderError) as excinfo:
        create_embedding("a memory entry", credentials=credentials)
    message = str(excinfo.value)
    assert f"{TEST_VENDOR}noembed" in message
    assert MESSAGES_PROTOCOL in message
    assert "no embeddings endpoint" in message
    assert "EMBEDDING_API_BASE" in message
    assert stub.requests == []
    assert row.protocol == MESSAGES_PROTOCOL


# --------------------------------------------------------------------------- #
# capabilities as a real gate: empty means undeclared and passes, non-empty is a
# whitelist checked before the adapter is picked, so a refused call never dials.
# --------------------------------------------------------------------------- #


def test_declared_capability_passes_and_undeclared_capability_is_refused(vendor_stub, db):
    stub = vendor_stub(_json_reply({"content": [{"type": "text", "text": "answered"}], "usage": {}}))
    _, allowed = _messages_row(db, stub, f"{TEST_VENDOR}ok", models=["claude-sonnet-x"], capabilities=["chat"])
    assert chat_completion(model="claude-sonnet-x", prompt="hello", credentials=allowed)["output"] == "answered"
    assert len(stub.requests) == 1

    _, refused = _messages_row(
        db, stub, f"{TEST_VENDOR}narr", models=["claude-sonnet-x"], capabilities=["embedding"]
    )
    with pytest.raises(ModelProviderError) as chat_refused:
        chat_completion(model="claude-sonnet-x", prompt="hello", credentials=refused)
    assert f"{TEST_VENDOR}narr" in str(chat_refused.value)
    assert "does not declare the capability 'chat'" in str(chat_refused.value)
    assert "embedding only" in str(chat_refused.value)
    assert len(stub.requests) == 1

    # Ordering probe: the gate is consulted before the adapter is picked, so even a protocol
    # without a registered adapter has to answer with the capability, not with the adapter.
    with pytest.raises(ModelProviderError, match="does not declare the capability 'chat'"):
        chat_completion(
            model="claude-sonnet-x",
            prompt="hello",
            credentials=replace(refused, protocol="gemini-generate-content"),
        )
    with pytest.raises(ModelProviderError, match="has no registered adapter"):
        chat_completion(
            model="claude-sonnet-x",
            prompt="hello",
            credentials=replace(refused, capabilities=("chat",), protocol="gemini-generate-content"),
        )
    assert len(stub.requests) == 1


def test_stream_and_embedding_entries_apply_the_same_gate(vendor_stub, db):
    stub = vendor_stub(_sse_reply([("content_block_delta", {"delta": {"type": "text_delta", "text": "x"}}),
                                  ("message_stop", {"type": "message_stop"})]))
    _, no_stream = _messages_row(db, stub, f"{TEST_VENDOR}nst", capabilities=["embedding"])
    with pytest.raises(ModelProviderError, match=f"{TEST_VENDOR}nst.*'chat'"):
        _read_stream(no_stream)
    assert stub.requests == []
    with pytest.raises(ModelProviderError, match="does not declare the capability 'chat'"):
        _read_stream(replace(no_stream, protocol="gemini-generate-content"))
    with pytest.raises(ModelProviderError, match="has no registered adapter"):
        _read_stream(
            replace(no_stream, capabilities=("chat",), protocol="gemini-generate-content")
        )
    assert stub.requests == []

    _, no_embed = _messages_row(db, stub, f"{TEST_VENDOR}nemb", capabilities=["chat"])
    with pytest.raises(ModelProviderError, match=f"{TEST_VENDOR}nemb.*'embedding'.*chat only"):
        create_embedding("text", credentials=no_embed)
    assert stub.requests == []

    # The gate runs before the adapter is picked, so a capability mismatch is what the caller
    # hears about even when the protocol itself would also be refused.
    ghost = replace(no_embed, protocol="gemini-generate-content")
    with pytest.raises(ModelProviderError, match="does not declare the capability 'embedding'"):
        create_embedding("text", credentials=ghost)
    with pytest.raises(ModelProviderError, match="has no registered adapter"):
        create_embedding(
            "text",
            credentials=replace(no_embed, capabilities=(), protocol="gemini-generate-content"),
        )


def test_undeclared_capabilities_still_pass_so_the_embedding_layer_is_untouched(db):
    # Every built-in row declares chat, and the vector deployment is built from
    # EMBEDDING_* rather than from a row: both must keep working after the gate lands.
    assert row_capabilities(resolve_provider(db, "platform")) == ("chat",)
    assert embedding_credentials().capabilities == ()
    require_capability(embedding_credentials(), "embedding")
    require_capability(ProviderCredentials("http://127.0.0.1:9/v1", "token"), "anything")


def test_chain_skips_a_fallback_whose_declared_capabilities_exclude_chat(vendor_stub, db):
    chat_stub = vendor_stub(_json_reply({"content": [{"type": "text", "text": "primary answered"}], "usage": {}}))
    _vendor(db, f"{TEST_VENDOR}veconly", protocol=MESSAGES_PROTOCOL, base_url=chat_stub.base_url,
            api_key_encrypted=encrypt_credential("vec-token"), models=["claude-sonnet-x"],
            capabilities=["embedding"])
    primary = _primary(f"{TEST_VENDOR}head3", [f"{TEST_VENDOR}veconly"])
    chain = attempt_chain(db, primary, "m1")

    assert [attempt.outcome for attempt in chain] == ["pending", "skipped"]
    assert chain[1].credentials is None
    assert "does not include 'chat'" in chain[1].detail
    assert chain[1].detail.startswith(f"provider '{TEST_VENDOR}veconly' declares capabilities embedding")


def test_chain_still_uses_a_fallback_that_declares_chat(vendor_stub, db):
    refusing = vendor_stub(_json_reply({"error": {"type": "overloaded_error"}}, status=529))
    answering = vendor_stub(_json_reply({"content": [{"type": "text", "text": "fallback answered"}], "usage": {}}))
    _vendor(db, f"{TEST_VENDOR}busy", protocol=MESSAGES_PROTOCOL, base_url=refusing.base_url,
            api_key_encrypted=encrypt_credential("busy-token"), models=["claude-sonnet-x"],
            capabilities=["chat"], fallback_providers=[f"{TEST_VENDOR}fallback2"])
    _vendor(db, f"{TEST_VENDOR}fallback2", protocol=MESSAGES_PROTOCOL, base_url=answering.base_url,
            api_key_encrypted=encrypt_credential("fb-token"), models=["claude-sonnet-x"], capabilities=["chat"])
    chain = attempt_chain(
        db, credentials_for_row(db, db.get(ModelProvider, f"{TEST_VENDOR}busy")), "claude-sonnet-x"
    )
    assert [attempt.outcome for attempt in chain] == ["pending", "pending"]

    result, ledger = chat_completion_with_failover(db, chain, prompt="hello")

    assert result["output"] == "fallback answered"
    assert result["protocol"] == MESSAGES_PROTOCOL
    assert [entry["outcome"] for entry in ledger.as_dict()] == ["failed", "succeeded"]
    assert len(refusing.requests) == 1
    assert len(answering.requests) == 1
    assert answering.path == "/v1/messages"
    assert answering.headers["x-api-key"] == "fb-token"


def test_chain_switch_never_dials_a_capability_mismatch(vendor_stub, db):
    refusing = vendor_stub(_json_reply({"error": "no"}, status=500))
    silent = vendor_stub(_json_reply({"content": [{"type": "text", "text": "must not be asked"}], "usage": {}}))
    _vendor(db, f"{TEST_VENDOR}vec2", protocol=MESSAGES_PROTOCOL, base_url=silent.base_url,
            api_key_encrypted=encrypt_credential("vec-token"), models=["claude-sonnet-x"],
            capabilities=["embedding"])
    _vendor(db, f"{TEST_VENDOR}busy2", protocol=MESSAGES_PROTOCOL, base_url=refusing.base_url,
            api_key_encrypted=encrypt_credential("busy-token"), models=["claude-sonnet-x"],
            capabilities=["chat"], fallback_providers=[f"{TEST_VENDOR}vec2"])
    chain = attempt_chain(
        db, credentials_for_row(db, db.get(ModelProvider, f"{TEST_VENDOR}busy2")), "claude-sonnet-x"
    )
    assert [attempt.outcome for attempt in chain] == ["pending", "skipped"]

    with pytest.raises(ModelProviderError, match=f"{TEST_VENDOR}vec2/claude-sonnet-x=skipped"):
        chat_completion_with_failover(db, chain, prompt="hello")

    assert len(refusing.requests) == 1
    assert silent.requests == []


def test_unknown_spend_attempt_withholds_the_next_vendor(vendor_stub, db, caplog):
    """The other half of the rule the 529 case above grades: a maybe-served call is never re-dialled.

    ``test_chain_still_uses_a_fallback_that_declares_chat`` reads HTTP 529 as provably unbilled and
    dials the fallback. Same harness, code 408 -- "I may have been working on it" -- and the fallback
    must stay undialled, because dialling it would pay twice for one prompt.
    """
    stalled = vendor_stub(_json_reply({"error": {"message": "response timeout"}}, status=408))
    waiting = vendor_stub(_json_reply({"content": [{"type": "text", "text": "must not be dialled"}], "usage": {}}))
    _vendor(db, f"{TEST_VENDOR}stalled", protocol=MESSAGES_PROTOCOL, base_url=stalled.base_url,
            api_key_encrypted=encrypt_credential("stall-token"), models=["claude-sonnet-x"],
            capabilities=["chat"], fallback_providers=[f"{TEST_VENDOR}waiting"])
    _vendor(db, f"{TEST_VENDOR}waiting", protocol=MESSAGES_PROTOCOL, base_url=waiting.base_url,
            api_key_encrypted=encrypt_credential("wait-token"), models=["claude-sonnet-x"],
            capabilities=["chat"])
    chain = attempt_chain(
        db, credentials_for_row(db, db.get(ModelProvider, f"{TEST_VENDOR}stalled")), "claude-sonnet-x"
    )
    assert [attempt.outcome for attempt in chain] == ["pending", "pending"]

    with caplog.at_level(logging.INFO, logger="hermes.audit"), pytest.raises(ModelProviderError) as raised:
        chat_completion_with_failover(db, chain, prompt="hello")

    assert raised.value.spend == SPEND_UNKNOWN
    assert "ended with an unknown outcome" in str(raised.value)
    assert [attempt.outcome for attempt in chain] == ["unknown", "pending"]
    assert len(stalled.requests) == 1
    assert waiting.requests == []
    stopped = [r for r in caplog.records if getattr(r, "audit_event", "") == "model_provider_failover_stopped"]
    assert [r.withheld for r in stopped] == [f"{TEST_VENDOR}waiting"]


def _drain_chain(db, chain):
    """Stream a failover chain to the end, keeping both the chunks and the refusal it stops on."""

    async def consume():
        chunks = []
        try:
            async for chunk in chat_completion_stream_with_failover(db, chain, prompt="hello"):
                chunks.append(chunk)
        except ModelProviderError as exc:
            return chunks, exc
        return chunks, None

    return asyncio.run(consume())


def test_stream_chain_also_withholds_the_next_vendor_on_an_unknown_spend(vendor_stub, db, caplog):
    """K1 on the streamed leg, plus the second reason a stream may not switch.

    A 408 before any chunk mirrors the non-stream case above. A stream that emits text and then
    truncates is the other reason: the caller already holds a partial answer, so a second vendor
    would interleave two replies in one response even if the spend were known.
    """
    stalled = vendor_stub(_json_reply({"error": {"message": "response timeout"}}, status=408))
    waiting = vendor_stub(_json_reply({"content": [{"type": "text", "text": "must not be dialled"}], "usage": {}}))
    _vendor(db, f"{TEST_VENDOR}sstall", protocol=MESSAGES_PROTOCOL, base_url=stalled.base_url,
            api_key_encrypted=encrypt_credential("sstall-token"), models=["claude-sonnet-x"],
            capabilities=["chat"], fallback_providers=[f"{TEST_VENDOR}swait"])
    _vendor(db, f"{TEST_VENDOR}swait", protocol=MESSAGES_PROTOCOL, base_url=waiting.base_url,
            api_key_encrypted=encrypt_credential("swait-token"), models=["claude-sonnet-x"],
            capabilities=["chat"])
    chain = attempt_chain(
        db, credentials_for_row(db, db.get(ModelProvider, f"{TEST_VENDOR}sstall")), "claude-sonnet-x"
    )

    with caplog.at_level(logging.INFO, logger="hermes.audit"):
        chunks, raised = _drain_chain(db, chain)

    assert chunks == []
    assert isinstance(raised, ModelProviderError)
    assert raised.spend == SPEND_UNKNOWN
    assert "no further provider was dialled" in str(raised)
    assert [attempt.outcome for attempt in chain] == ["unknown", "pending"]
    assert len(stalled.requests) == 1
    assert waiting.requests == []
    stopped = [r for r in caplog.records if getattr(r, "audit_event", "") == "model_provider_failover_stopped"]
    assert [r.withheld for r in stopped] == [f"{TEST_VENDOR}swait"]

    cut = vendor_stub(_sse_reply([
        ("message_start", {"type": "message_start"}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": "half"}}),
    ]))
    interleaved = vendor_stub(_json_reply({"content": [{"type": "text", "text": "must not be interleaved"}], "usage": {}}))
    _vendor(db, f"{TEST_VENDOR}scut", protocol=MESSAGES_PROTOCOL, base_url=cut.base_url,
            api_key_encrypted=encrypt_credential("scut-token"), models=["claude-sonnet-x"],
            capabilities=["chat"], fallback_providers=[f"{TEST_VENDOR}sinter"])
    _vendor(db, f"{TEST_VENDOR}sinter", protocol=MESSAGES_PROTOCOL, base_url=interleaved.base_url,
            api_key_encrypted=encrypt_credential("sinter-token"), models=["claude-sonnet-x"],
            capabilities=["chat"])
    cut_chain = attempt_chain(
        db, credentials_for_row(db, db.get(ModelProvider, f"{TEST_VENDOR}scut")), "claude-sonnet-x"
    )
    cut_chunks, cut_raised = _drain_chain(db, cut_chain)

    assert cut_chunks == ["half"], "the partial answer had already reached the caller"
    assert isinstance(cut_raised, ModelProviderError)
    assert "output was already streamed" in str(cut_raised)
    assert len(cut.requests) == 1
    assert interleaved.requests == []
    # The emitted case stops for the streaming reason, not the spend reason: no second stop event.
    assert len([r for r in caplog.records if getattr(r, "audit_event", "") == "model_provider_failover_stopped"]) == 1
