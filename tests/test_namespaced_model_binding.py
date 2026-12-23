"""Binding a namespaced vendor id: what the write path stores and reads back.

``tests/test_model_ref.py`` grades the parser alone. These cases grade the two routes that use
it, because the whole point of the registry-aware split is that an OpenRouter-style id such as
``z-ai/glm-5.3:free`` survives the write path instead of being refused as "more than one
separator". Every expectation below is a literal string written in this file.
"""

from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import Agent, ModelProvider

ADMIN = {"Authorization": "Bearer change-me"}
TENANT_KEY = "namespaced-binding-key-123"
TENANT = {"Authorization": f"Bearer {TENANT_KEY}"}
OPENROUTER_URL = "https://openrouter.ai/api/v1"


@dataclass
class Env:
    client: TestClient
    db: Session


@pytest.fixture
def env(tmp_path, monkeypatch) -> Env:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'namespaced.db'}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    monkeypatch.setattr(settings, "enforce_model_catalog", True)
    app.dependency_overrides[get_db] = lambda: session
    try:
        client = TestClient(app)
        created = client.post(
            "/v1/admin/tenants",
            headers=ADMIN,
            json={"name": "Namespaced Tenant", "api_key": TENANT_KEY, "concurrency_limit": 5},
        )
        assert created.status_code == 201, created.text
        # A stored vendor key means these cases need no api_token of their own.
        session.add(
            ModelProvider(
                id="openrouter",
                name="OpenRouter",
                base_url=OPENROUTER_URL,
                protocol="openai-chat-completions",
                api_key_encrypted="stub-vendor-ciphertext",
                models=["openrouter/free", "z-ai/glm-5.3:free", "meta-llama/llama-3.3-70b"],
                enabled=True,
            )
        )
        session.commit()
        yield Env(client=client, db=session)
    finally:
        app.dependency_overrides.pop(get_db, None)
        session.close()
        engine.dispose()


def stored(env: Env, agent_id: str) -> tuple[str, str]:
    agent = env.db.query(Agent).filter(Agent.id == agent_id).one()
    env.db.expire(agent)
    return agent.model_provider, agent.model


def test_post_agent_splits_a_registered_provider_off_a_multi_segment_model(env: Env):
    response = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={"name": "Router", "model": "openrouter/openrouter/free", "memory_mode": "none"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    agent_id = body["id"]
    assert body["model"] == "openrouter/free"
    assert body["model_provider"] == "openrouter"
    assert body["model_ref"] == "openrouter/openrouter/free"
    # One fact per column: the bare vendor id is stored, the unified text is composed on read.
    assert stored(env, agent_id) == ("openrouter", "openrouter/free")


def test_post_agent_keeps_every_segment_after_the_provider_in_the_model(env: Env):
    response = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={
            "name": "Three Segments",
            "model": "openrouter/meta-llama/llama-3.3-70b",
            "memory_mode": "none",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["model"] == "meta-llama/llama-3.3-70b"
    assert response.json()["model_ref"] == "openrouter/meta-llama/llama-3.3-70b"


def test_put_model_provider_stores_a_namespaced_vendor_id_verbatim(env: Env):
    created = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={"name": "GLM", "model": "openrouter/openrouter/free", "memory_mode": "none"},
    )
    assert created.status_code == 201, created.text
    agent_id = created.json()["id"]

    response = env.client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers=TENANT,
        json={"provider": "openrouter", "model": "z-ai/glm-5.3:free"},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "agent_id": agent_id,
        "provider": "openrouter",
        "model": "z-ai/glm-5.3:free",
        "model_ref": "openrouter/z-ai/glm-5.3:free",
        "model_tier": "auto",
        "api_token_configured": False,
        "provider_token_configured": True,
    }
    assert stored(env, agent_id) == ("openrouter", "z-ai/glm-5.3:free")


def test_put_model_provider_accepts_the_same_id_repeated_in_unified_form(env: Env):
    created = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={"name": "GLM Unified", "model": "openrouter/openrouter/free", "memory_mode": "none"},
    )
    assert created.status_code == 201, created.text
    agent_id = created.json()["id"]

    response = env.client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers=TENANT,
        json={"provider": "openrouter", "model": "openrouter/z-ai/glm-5.3:free"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["model"] == "z-ai/glm-5.3:free"
    assert response.json()["model_ref"] == "openrouter/z-ai/glm-5.3:free"


def test_put_model_provider_refuses_a_segment_that_overrides_the_selected_provider(env: Env):
    created = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={"name": "Contradiction", "model": "openrouter/openrouter/free", "memory_mode": "none"},
    )
    assert created.status_code == 201, created.text
    agent_id = created.json()["id"]

    response = env.client.put(
        f"/v1/agents/{agent_id}/model-provider",
        headers=TENANT,
        json={"provider": "openrouter", "model": "qwen/qwen-plus"},
    )
    assert response.status_code == 422, response.text
    assert "contradicts the selected provider 'openrouter'" in response.text
    # The refused call must have changed nothing.
    assert stored(env, agent_id) == ("openrouter", "openrouter/free")


def test_post_agent_refuses_an_empty_segment_around_the_separator(env: Env):
    response = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={"name": "Empty", "model": "openrouter/", "memory_mode": "none"},
    )
    assert response.status_code == 422, response.text
    assert "empty segment around '/'" in response.text


def test_post_agent_still_refuses_a_model_the_catalog_does_not_declare(env: Env):
    response = env.client.post(
        "/v1/agents",
        headers=TENANT,
        json={"name": "Undeclared", "model": "openrouter/nope/not-declared", "memory_mode": "none"},
    )
    assert response.status_code == 422, response.text
    assert "is not declared by an enabled row in model_providers" in response.text
