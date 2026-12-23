"""The model catalog has exactly one source: the ``model_providers`` rows.

These cases are the repository-side shape of the one-off probe that verified the
multi-vendor refactor (ledger §23.12.4～§23.12.7). Two rules they deliberately keep:

* every expectation is a literal written in this file, never a value computed with
  ``model_catalog_refs`` itself, so a broken derivation cannot grade itself correct;
* each case runs against its own temporary SQLite file through a ``get_db`` override,
  so disabling built-in vendor rows here cannot leak into the rest of the suite.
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
from app.models import ModelProvider
from app.providers import model_catalog_refs

ADMIN = {"Authorization": "Bearer change-me"}
TENANT_KEY = "catalog-derive-key-123456"
TENANT = {"Authorization": f"Bearer {TENANT_KEY}"}


@dataclass
class Env:
    client: TestClient
    db: Session


@pytest.fixture
def env(tmp_path, monkeypatch) -> Env:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'catalog.db'}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    monkeypatch.setattr(settings, "enforce_model_catalog", True)
    # One session for both sides: the app and the assertions read the same rows, and no
    # second SQLite connection can hold a write lock.
    app.dependency_overrides[get_db] = lambda: session
    try:
        client = TestClient(app)
        created = client.post(
            "/v1/admin/tenants",
            headers=ADMIN,
            json={"name": "Catalog Tenant", "api_key": TENANT_KEY, "concurrency_limit": 5},
        )
        assert created.status_code == 201, created.text
        yield Env(client=client, db=session)
    finally:
        app.dependency_overrides.pop(get_db, None)
        session.close()
        engine.dispose()


def catalog(db: Session) -> set[str]:
    """The derived catalog as ``<provider>/<model>`` texts, via the function under test."""
    return {ref.text for ref in model_catalog_refs(db)}


def endpoint_chat_refs(env: Env) -> set[str]:
    body = env.client.get("/v1/models", headers=TENANT).json()
    return {e["model_ref"] for e in body["data"] if e["capabilities"] == ["chat"]}


def seed_production_shape(db: Session) -> None:
    """Four rows in the shape the live deployment holds: an empty ``platform`` row, two
    curated vendors, one disabled vendor, one vendor whose default is not in its list."""
    db.add_all(
        [
            ModelProvider(id="platform", name="平台默认", protocol="openai-chat-completions",
                          models=[], capabilities=["chat"], enabled=True),
            ModelProvider(id="openai", name="OpenAI", base_url="https://api.openai.com/v1",
                          protocol="openai-chat-completions", models=["gpt-4.1", "gpt-4o"],
                          capabilities=["chat"], enabled=True),
            ModelProvider(id="qwen", name="千问",
                          base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                          protocol="openai-chat-completions", models=["qwen-max"],
                          capabilities=["chat"], enabled=False),
            ModelProvider(id="deepseek", name="DeepSeek", base_url="https://api.deepseek.com/v1",
                          protocol="openai-chat-completions", models=["deepseek-chat"],
                          default_model="deepseek-reasoner", capabilities=["chat"], enabled=True),
        ]
    )
    db.commit()


# --------------------------------------------------------------------------- #
# The second copy of the fact is gone from the settings object
# --------------------------------------------------------------------------- #


def test_settings_no_longer_carries_a_second_catalog_copy():
    assert not hasattr(settings, "available_models")
    assert not hasattr(settings, "model_catalog")
    assert isinstance(settings.enforce_model_catalog, bool)


# --------------------------------------------------------------------------- #
# Positive ruler: the derived set equals a literal, not a recomputation
# --------------------------------------------------------------------------- #


def test_derivation_matches_the_hardcoded_expectation(env: Env):
    seed_production_shape(env.db)

    assert catalog(env.db) == {
        "platform/gpt-4o-mini",
        "openai/gpt-4.1",
        "openai/gpt-4o",
        "deepseek/deepseek-chat",
        "deepseek/deepseek-reasoner",
    }


def test_disabled_vendor_contributes_no_model_at_all(env: Env):
    seed_production_shape(env.db)
    got = catalog(env.db)

    assert "qwen/qwen-max" not in got
    assert not any(ref.startswith("qwen/") for ref in got)


def test_default_model_outside_the_list_still_contributes_one_entry(env: Env):
    seed_production_shape(env.db)
    got = catalog(env.db)

    assert "deepseek/deepseek-reasoner" in got
    assert "deepseek/deepseek-chat" in got


def test_empty_builtin_row_still_answers_with_its_declared_default(env: Env):
    """A built-in row that declares nothing must not make the vendor unusable, and filling
    the gap is a read: the row keeps its own empty declaration on disk."""
    seed_production_shape(env.db)

    assert "platform/gpt-4o-mini" in catalog(env.db)
    assert env.db.get(ModelProvider, "platform").models == []


def test_reading_the_catalog_never_writes_the_registry(env: Env):
    """The catalog is derived, so a read on an empty table must not insert rows."""
    assert env.db.query(ModelProvider).count() == 0

    assert catalog(env.db) == {
        "platform/gpt-4o-mini",
        "openai/gpt-4.1",
        "openai/gpt-4.1-mini",
        "openai/gpt-4o",
        "openai/gpt-4o-mini",
        "qwen/qwen-max",
        "qwen/qwen-plus",
        "qwen/qwen-turbo",
        "qwen/qwen-long",
        "deepseek/deepseek-chat",
        "deepseek/deepseek-reasoner",
    }
    assert env.db.query(ModelProvider).count() == 0


def test_curated_models_are_never_overwritten_by_builtin_defaults(env: Env):
    seed_production_shape(env.db)
    env.db.get(ModelProvider, "openai").models = ["curated-only"]
    env.db.commit()

    got = catalog(env.db)
    assert "openai/curated-only" in got
    assert "openai/gpt-4.1" not in got
    assert "openai/gpt-4o" not in got


def test_derivation_is_idempotent_and_deduplicated(env: Env):
    seed_production_shape(env.db)
    env.db.add(ModelProvider(id="dupvendor", name="Dup", base_url="https://dup.example/v1",
                             protocol="openai-chat-completions", models=["m1", "m1", " m2 "],
                             default_model="m1", capabilities=["chat"], enabled=True))
    env.db.commit()

    first = model_catalog_refs(env.db)
    again = model_catalog_refs(env.db)
    assert [ref.text for ref in first] == [ref.text for ref in again]
    assert len(first) == len({ref.text for ref in first})
    assert {"dupvendor/m1", "dupvendor/m2"} <= catalog(env.db)


# --------------------------------------------------------------------------- #
# Single source: editing the row moves the catalog view in the same round
# --------------------------------------------------------------------------- #


def test_vendor_row_edit_moves_the_catalog_in_the_same_round(env: Env):
    seed_production_shape(env.db)

    patched = env.client.patch("/v1/admin/model-providers/openai", headers=ADMIN,
                               json={"models": ["curated-only", "gpt-4.1-mini"]})
    assert patched.status_code == 200, patched.text

    listed = endpoint_chat_refs(env)
    assert "openai/gpt-4.1-mini" in listed
    assert "openai/gpt-4o" not in listed
    # No environment change and no restart: endpoint and derivation read the same rows.
    assert listed == catalog(env.db) == {"platform/gpt-4o-mini", "openai/curated-only",
                                         "openai/gpt-4.1-mini", "deepseek/deepseek-chat",
                                         "deepseek/deepseek-reasoner"}


def test_models_endpoint_is_enforced_and_keeps_the_embedding_entry(env: Env):
    seed_production_shape(env.db)

    body = env.client.get("/v1/models", headers=TENANT).json()
    assert body["enforced"] is True
    assert endpoint_chat_refs(env) == catalog(env.db)
    chat_providers = {e["provider"] for e in body["data"] if e["capabilities"] == ["chat"]}
    assert {"platform", "openai", "deepseek"} <= chat_providers
    assert "qwen" not in chat_providers
    assert any(e["capabilities"] == ["embedding"] for e in body["data"])


# --------------------------------------------------------------------------- #
# Red side: a model outside the derived catalog is refused, naming the table
# --------------------------------------------------------------------------- #


def test_agent_create_admits_catalog_members_and_refuses_the_rest_with_422(env: Env):
    seed_production_shape(env.db)

    admitted = env.client.post("/v1/agents", headers=TENANT,
                               json={"name": "In", "system_prompt": "x",
                                     "model": "openai/gpt-4.1", "memory_mode": "none"})
    assert admitted.status_code == 201, admitted.text
    assert admitted.json()["model_ref"] == "openai/gpt-4.1"
    env.client.delete(f"/v1/agents/{admitted.json()['id']}", headers=TENANT)

    ghost = env.client.post("/v1/agents", headers=TENANT,
                            json={"name": "Out", "system_prompt": "x",
                                  "model": "openai/ghost-model", "memory_mode": "none"})
    assert ghost.status_code == 422, ghost.text
    detail = ghost.json()["detail"]
    assert "model_providers" in detail, detail
    assert "AVAILABLE_MODELS" not in detail, detail
    assert "openai/gpt-4.1" in detail, detail


def test_bare_model_name_falls_back_to_the_platform_provider(env: Env):
    seed_production_shape(env.db)

    bare = env.client.post("/v1/agents", headers=TENANT,
                           json={"name": "Bare", "system_prompt": "x",
                                 "model": "gpt-4o-mini", "memory_mode": "none"})
    assert bare.status_code == 201, bare.text
    assert bare.json()["model_ref"] == "platform/gpt-4o-mini"
    assert bare.json()["model_provider"] == "platform"
    env.client.delete(f"/v1/agents/{bare.json()['id']}", headers=TENANT)


def test_disabled_vendor_is_refused_before_the_empty_catalog_verdict(env: Env):
    """Ordering trap 1: provider resolution outranks the catalog verdict, so a disabled
    vendor answers 422 "disabled" even while the derived catalog is empty."""
    seed_production_shape(env.db)
    for provider_id in ("platform", "openai", "deepseek"):
        assert env.client.patch(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN,
                                json={"enabled": False}).status_code == 200
    assert catalog(env.db) == set()

    response = env.client.post("/v1/agents", headers=TENANT,
                               json={"name": "Disabled", "system_prompt": "x",
                                     "model": "qwen/qwen-max", "memory_mode": "none"})
    assert response.status_code == 422, response.text
    assert "disabled" in response.json()["detail"]
    assert "ENFORCE_MODEL_CATALOG" not in response.json()["detail"]


# --------------------------------------------------------------------------- #
# The 503 cell: reachable shape, its refutation, and the switch
# --------------------------------------------------------------------------- #


def empty_catalog_shape(env: Env) -> None:
    """Ordering trap 2: deleting every row makes ``list_providers`` re-seed the built-ins,
    so the empty catalog has to be built from a self-created row that declares nothing."""
    created = env.client.post("/v1/admin/model-providers", headers=ADMIN,
                              json={"id": "probev", "name": "探针自建",
                                    "base_url": "https://api.deepseek.com/v1",
                                    "protocol": "openai-chat-completions",
                                    "models": [], "enabled": True})
    assert created.status_code == 201, created.text
    refused = env.client.delete("/v1/admin/model-providers/platform", headers=ADMIN)
    assert refused.status_code == 409, refused.text
    for provider_id in ("platform", "openai", "qwen", "deepseek"):
        assert env.client.patch(f"/v1/admin/model-providers/{provider_id}", headers=ADMIN,
                                json={"enabled": False}).status_code == 200
    assert catalog(env.db) == set()


def test_empty_catalog_answers_503_and_refill_turns_the_same_request_into_201(env: Env):
    seed_production_shape(env.db)
    empty_catalog_shape(env)

    empty = env.client.post("/v1/agents", headers=TENANT,
                            json={"name": "Empty", "system_prompt": "x",
                                  "model": "probev/m1", "memory_mode": "none"})
    assert empty.status_code == 503, empty.text
    detail = empty.json()["detail"]
    assert "model_providers" in detail and "ENFORCE_MODEL_CATALOG" in detail, detail

    # Refutation: the only change is that row's own declaration, so the 503 is reachable
    # data and not a branch that fires whatever the vendor row says.
    assert env.client.patch("/v1/admin/model-providers/probev", headers=ADMIN,
                            json={"models": ["m1"]}).status_code == 200
    assert catalog(env.db) == {"probev/m1"}
    filled = env.client.post("/v1/agents", headers=TENANT,
                             json={"name": "Filled", "system_prompt": "x",
                                   "model": "probev/m1", "memory_mode": "none"})
    assert filled.status_code == 201, filled.text
    env.client.delete(f"/v1/agents/{filled.json()['id']}", headers=TENANT)


def test_switch_off_admits_the_same_empty_catalog_shape(env: Env, monkeypatch):
    seed_production_shape(env.db)
    empty_catalog_shape(env)

    control = env.client.post("/v1/agents", headers=TENANT,
                              json={"name": "Guard", "system_prompt": "x",
                                    "model": "probev/m2", "memory_mode": "none"})
    assert control.status_code == 503, control.text

    monkeypatch.setattr(settings, "enforce_model_catalog", False)
    assert catalog(env.db) == set()
    admitted = env.client.post("/v1/agents", headers=TENANT,
                               json={"name": "Off", "system_prompt": "x",
                                     "model": "probev/m2", "memory_mode": "none"})
    assert admitted.status_code == 201, admitted.text
    env.client.delete(f"/v1/agents/{admitted.json()['id']}", headers=TENANT)


def test_models_endpoint_refuses_a_caller_without_a_tenant_key(env):
    """The K7 gate's refusal direction: the catalog is no longer a public vendor listing.

    Every other case in this file reads ``/v1/models`` with the tenant key attached, so none of
    them could tell a gate from an open route. Two refusal shapes are named separately because
    they come from two different branches, and the keyed call is kept as the control that the
    route still serves at all.
    """
    anonymous = env.client.get("/v1/models")
    assert anonymous.status_code == 401, anonymous.text
    assert anonymous.json()["detail"] == "Bearer API key required"

    unknown_key = env.client.get("/v1/models", headers={"Authorization": "Bearer no-such-key-0123456789"})
    assert unknown_key.status_code == 401, unknown_key.text
    assert unknown_key.json()["detail"] == "Invalid API key"

    # The administrator key is a second refusal branch: it authenticates, but carries no tenant.
    as_admin = env.client.get("/v1/models", headers=ADMIN)
    assert as_admin.status_code == 403, as_admin.text
    assert "cannot act as a tenant key" in as_admin.json()["detail"]

    keyed = env.client.get("/v1/models", headers=TENANT)
    assert keyed.status_code == 200, keyed.text
    assert keyed.json()["data"]
