"""M3 subscription tests: three decision paths, one row per pair, and no new auth branch.

Every reading is taken through the HTTP surface, because the batch criterion is what a caller
observes: approve, reject and re-apply must each be reportable, and the administrator key must
stay out of the tenant routes exactly as it was before this table existed.
"""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.marketplace import subscription_entry
from app.models import MarketplaceSubscription

client = TestClient(app)
ADMIN = {"Authorization": "Bearer change-me"}
PROBE_MODEL = "gpt-4o-mini"


def _tenant(api_key: str, name: str) -> str:
    created = client.post(
        "/v1/admin/tenants",
        headers=ADMIN,
        json={"name": name, "api_key": api_key, "concurrency_limit": 5},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _vendor(provider_id: str, models: list[str] | None = None) -> str:
    created = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN,
        json={
            "id": provider_id,
            "name": f"{provider_id} 内部名",
            "base_url": "http://vendor.invalid:8099/v1",
            "models": models if models is not None else [PROBE_MODEL],
            "enabled": True,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _product(provider_id: str, model_ref: str = PROBE_MODEL, **overrides) -> str:
    body = {
        "provider_id": provider_id,
        "model_ref": model_ref,
        "display_name": f"探针产品 {provider_id}",
        "summary": "订阅判定用",
        "category": "probe-sub",
        "input_unit_price": 125,
        "output_unit_price": 500,
    }
    body.update(overrides)
    created = client.post("/v1/admin/model-products", headers=ADMIN, json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _publish(product_id: str, targets: list[dict]) -> None:
    response = client.put(
        f"/v1/admin/model-products/{product_id}/publications", headers=ADMIN, json={"targets": targets}
    )
    assert response.status_code == 200, response.text


def _apply(api_key: str, product_id: str, reason: str = "需要接入") -> tuple[int, dict]:
    response = client.post(
        "/v1/marketplace/subscriptions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"product_id": product_id, "requested_reason": reason},
    )
    try:
        return response.status_code, response.json()
    except AssertionError:
        return response.status_code, {"detail": response.text}


def _mine(api_key: str) -> list[dict]:
    response = client.get("/v1/marketplace/subscriptions", headers={"Authorization": f"Bearer {api_key}"})
    assert response.status_code == 200, response.text
    return response.json()


def _admin_list(status: str | None = None) -> list[dict]:
    params = {"status": status} if status else {}
    response = client.get("/v1/admin/marketplace/subscriptions", headers=ADMIN, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _decide(subscription_id: str, decision: str) -> tuple[int, dict]:
    response = client.post(
        f"/v1/admin/marketplace/subscriptions/{subscription_id}/decision",
        headers=ADMIN,
        json={"decision": decision},
    )
    try:
        return response.status_code, response.json()
    except AssertionError:
        return response.status_code, {"detail": response.text}


def _rows_for(*product_ids: str) -> list[MarketplaceSubscription]:
    db = SessionLocal()
    try:
        return db.query(MarketplaceSubscription).filter(MarketplaceSubscription.product_id.in_(product_ids)).all()
    finally:
        db.close()


def test_approve_path_records_decider_and_refuses_a_second_decision():
    vendor = _vendor("mkt3-approve")
    product_id = _product(vendor)
    _publish(product_id, [{"audience": "all_tenants"}])
    tenant_key = "mkt3-approve-tenant-key"
    tenant_id = _tenant(tenant_key, "MKT3 Approve")

    status, created = _apply(tenant_key, product_id, reason="上线需要")
    assert status == 201, created
    assert created["status"] == "pending"
    assert created["tenant_id"] == tenant_id
    assert created["requested_reason"] == "上线需要"
    assert created["decided_by"] is None and created["decided_at"] is None
    assert created["display_name"] and created["model_name"] == PROBE_MODEL

    dup_status, dup = _apply(tenant_key, product_id, reason="重复提交")
    assert dup_status == 200, dup
    assert dup["id"] == created["id"]
    assert dup["status"] == "pending"
    assert dup["requested_reason"] == "上线需要", "a repeat application must not overwrite a pending reason"
    assert len(_rows_for(product_id)) == 1

    pending = [row for row in _admin_list("pending") if row["id"] == created["id"]]
    assert len(pending) == 1 and pending[0]["tenant_id"] == tenant_id

    status, approved = _decide(created["id"], "approve")
    assert status == 200, approved
    assert approved["status"] == "approved"
    assert approved["decided_by"] == "admin"
    assert approved["decided_at"]

    again_status, again = _decide(created["id"], "reject")
    assert again_status == 409, again
    detail = again["detail"]
    assert "approved" in detail and created["id"] in detail and "pending" in detail
    assert len(_rows_for(product_id)) == 1
    assert _rows_for(product_id)[0].decided_by == approved["decided_by"]


def test_reject_path_then_reapplication_reopens_the_same_row():
    vendor = _vendor("mkt3-reject")
    product_id = _product(vendor)
    _publish(product_id, [{"audience": "all_tenants"}])
    tenant_key = "mkt3-reject-tenant-key"
    _tenant(tenant_key, "MKT3 Reject")

    _, first = _apply(tenant_key, product_id, reason="第一次申请")
    status, rejected = _decide(first["id"], "reject")
    assert status == 200, rejected
    assert rejected["status"] == "rejected" and rejected["decided_by"] == "admin"

    listed = [row for row in _mine(tenant_key) if row["id"] == first["id"]]
    assert len(listed) == 1 and listed[0]["status"] == "rejected"

    status, reopened = _apply(tenant_key, product_id, reason="补充了用途说明")
    assert status == 200, reopened
    assert reopened["id"] == first["id"]
    assert reopened["status"] == "pending"
    assert reopened["decided_by"] is None and reopened["decided_at"] is None
    assert reopened["requested_reason"] == "补充了用途说明"

    approved_status, approved = _decide(first["id"], "approve")
    assert approved_status == 200 and approved["status"] == "approved", approved
    assert len(_rows_for(product_id)) == 1


def test_a_tenant_only_lists_its_own_applications():
    key_a, key_b = "mkt3-isolation-a-key", "mkt3-isolation-b-key"
    id_a = _tenant(key_a, "MKT3 Isolation A")
    _tenant(key_b, "MKT3 Isolation B")

    vendor = _vendor("mkt3-isolation", models=[PROBE_MODEL, "probe-private-model"])
    shared = _product(vendor, display_name="共同产品")
    only_a = _product(vendor, model_ref="probe-private-model", display_name="A 专属产品")
    _publish(shared, [{"audience": "all_tenants"}])
    _publish(only_a, [{"audience": "tenant", "tenant_id": id_a}])

    _, applied_shared = _apply(key_a, shared)
    _, applied_private = _apply(key_a, only_a)
    assert {applied_shared["product_id"], applied_private["product_id"]} == {shared, only_a}
    assert len(_mine(key_a)) == 2

    assert _mine(key_b) == [], "tenant B must not see tenant A's rows"

    other_status, other = _apply(key_b, only_a)
    assert other_status == 422, other
    assert only_a in other["detail"] and "your tenant" in other["detail"]

    both = [row for row in _admin_list() if row["product_id"] == shared]
    assert [row["id"] for row in both] == [applied_shared["id"]] and both[0]["tenant_id"] == id_a


def test_application_gates_name_every_unmet_precondition():
    vendor = _vendor("mkt3-gates", models=[PROBE_MODEL, "probe-gate-model"])
    tenant_key = "mkt3-gates-tenant-key"
    _tenant(tenant_key, "MKT3 Gates")

    status, body = _apply(tenant_key, "00000000-0000-0000-0000-000000000000")
    assert status == 422
    assert "00000000-0000-0000-0000-000000000000" in body["detail"]
    assert "not a row in model_products" in body["detail"]

    # An empty id is refused one layer earlier, by the request schema, and says which field.
    empty = _apply(tenant_key, "")
    assert empty[0] == 422, empty
    assert "product_id" in json.dumps(empty[1], ensure_ascii=False), empty
    assert "not a row in model_products" not in json.dumps(empty[1], ensure_ascii=False)

    unpublished = _product(vendor, display_name="未发布产品")
    status, body = _apply(tenant_key, unpublished)
    assert status == 422, body
    assert "published neither to all tenants nor to your tenant" in body["detail"]

    switchable = _product(vendor, model_ref="probe-gate-model", display_name="可下架")
    _publish(switchable, [{"audience": "all_tenants"}])
    assert _apply(tenant_key, switchable)[0] == 201

    client.patch(f"/v1/admin/model-products/{switchable}", headers=ADMIN, json={"enabled": False})
    other_key = "mkt3-gates-other-tenant-key"
    _tenant(other_key, "MKT3 Gates Other")
    status, body = _apply(other_key, switchable)
    assert status == 422, body
    assert "is not enabled" in body["detail"]

    # A pair already applied for stays reportable after the shelf is pulled, so re-apply is 200.
    status, body = _apply(tenant_key, switchable)
    assert status == 200 and body["status"] == "pending", body

    vendor_b = _vendor("mkt3-gates-b")
    gated = _product(vendor_b)
    _publish(gated, [{"audience": "all_tenants"}])
    client.patch(f"/v1/admin/model-providers/{vendor_b}", headers=ADMIN, json={"enabled": False})
    third_key = "mkt3-gates-third-tenant-key"
    _tenant(third_key, "MKT3 Gates Third")
    status, body = _apply(third_key, gated)
    assert status == 422, body
    assert "disabled" in body["detail"] and vendor_b in body["detail"]


def test_admin_key_stays_out_of_tenant_routes_and_tenant_key_out_of_admin_routes():
    vendor = _vendor("mkt3-authz")
    product_id = _product(vendor)
    _publish(product_id, [{"audience": "all_tenants"}])
    tenant_key = "mkt3-authz-tenant-key"
    _tenant(tenant_key, "MKT3 Authz")

    assert client.get("/v1/marketplace/subscriptions", headers=ADMIN).status_code == 403
    no_key = client.get("/v1/marketplace/subscriptions")
    assert no_key.status_code == 401
    assert "Bearer API key required" in no_key.json()["detail"], "the refusal must be the missing-credential branch"
    assert client.post("/v1/marketplace/subscriptions", json={"product_id": product_id}).status_code == 401
    assert client.post(
        "/v1/marketplace/subscriptions", headers=ADMIN, json={"product_id": product_id}
    ).status_code == 403
    unknown_key = client.get(
        "/v1/marketplace/subscriptions", headers={"Authorization": "Bearer not-a-real-tenant-key"}
    )
    assert unknown_key.status_code == 401
    assert "Invalid API key" in unknown_key.json()["detail"]

    assert client.get("/v1/admin/marketplace/subscriptions").status_code == 401
    assert client.get(
        "/v1/admin/marketplace/subscriptions", headers={"Authorization": "Bearer wrong-key"}
    ).status_code == 401
    # ``require_admin`` answers 401 for any key that is not the administrator key, so a tenant
    # key is refused on the admin side exactly as a wrong key is; 403 is the tenant-side answer.
    assert client.get(
        "/v1/admin/marketplace/subscriptions", headers={"Authorization": f"Bearer {tenant_key}"}
    ).status_code == 401
    assert client.post(
        "/v1/admin/marketplace/subscriptions/anything/decision",
        headers={"Authorization": f"Bearer {tenant_key}"},
        json={"decision": "approve"},
    ).status_code == 401

    _, created = _apply(tenant_key, product_id)
    status, missing = _decide("nope", "approve")
    assert status == 404 and "nope" in missing["detail"]

    bad_body = client.post(
        f"/v1/admin/marketplace/subscriptions/{created['id']}/decision", headers=ADMIN, json={"decision": "maybe"}
    )
    assert bad_body.status_code == 422

    filtered = client.get("/v1/admin/marketplace/subscriptions", headers=ADMIN, params={"status": "archived"})
    assert filtered.status_code == 422
    detail = filtered.json()["detail"]
    assert "archived" in detail and "pending" in detail and "approved" in detail and "rejected" in detail


def test_the_decider_never_carries_the_admin_key():
    vendor = _vendor("mkt3-principal")
    product_id = _product(vendor)
    _publish(product_id, [{"audience": "all_tenants"}])
    tenant_key = "mkt3-principal-tenant-key"
    _tenant(tenant_key, "MKT3 Principal")

    _, first = _apply(tenant_key, product_id)
    _, approved = _decide(first["id"], "approve")
    # 2026-12-23 review H-1: the stamp is a fixed role word, so no key material of any shape
    # (raw or hashed) can appear; the old "admin:<fingerprint>" form only ever invited that question.
    assert approved["decided_by"] == "admin"

    body = json.dumps(approved, ensure_ascii=False)
    assert "change-me" not in body, "the response must not echo the administrator key"
    assert "sha256" not in body and ":" not in approved["decided_by"]

    listed = [row for row in _admin_list("approved") if row["id"] == first["id"]]
    assert len(listed) == 1 and listed[0]["decided_by"] == approved["decided_by"]


def test_tenant_payload_carries_no_vendor_internals():
    vendor = _vendor("mkt3-fields")
    product_id = _product(vendor, display_name="字段探针产品")
    _publish(product_id, [{"audience": "all_tenants"}])
    tenant_key = "mkt3-fields-tenant-key"
    tenant_id = _tenant(tenant_key, "MKT3 Fields")

    _, created = _apply(tenant_key, product_id, reason="   带空白的理由   ")
    assert created["requested_reason"] == "带空白的理由", "the reason is stored stripped"

    payload = _mine(tenant_key)
    entry = next(row for row in payload if row["id"] == created["id"])
    assert set(entry) == {
        "id",
        "tenant_id",
        "product_id",
        "status",
        "requested_reason",
        "decided_by",
        "decided_at",
        "created_at",
        "updated_at",
        "display_name",
        "model_name",
        "category",
        "currency",
        "priced",
    }
    assert entry["tenant_id"] == tenant_id and entry["product_id"] == product_id
    assert entry["display_name"] == "字段探针产品" and entry["model_name"] == PROBE_MODEL
    assert entry["priced"] is True and entry["currency"] == "USD"

    body = json.dumps(payload, ensure_ascii=False)
    for label in ("provider_id", "model_ref", "base_url", "api_key", "runtime_provider_ref"):
        assert f'"{label}"' not in body, f"subscription listing exposed {label}"
    assert vendor not in body, "subscription listing exposed the internal provider id"

    oversized = client.post(
        "/v1/marketplace/subscriptions",
        headers={"Authorization": f"Bearer {tenant_key}"},
        json={"product_id": product_id, "requested_reason": "x" * 1001},
    )
    assert oversized.status_code == 422


def test_one_row_per_pair_and_the_decision_shape_are_database_enforced():
    vendor = _vendor("mkt3-dbshape")
    product_id = _product(vendor)
    _publish(product_id, [{"audience": "all_tenants"}])
    key_a, key_b = "mkt3-dbshape-a-key", "mkt3-dbshape-b-key"
    id_a = _tenant(key_a, "MKT3 DBShape A")
    id_b = _tenant(key_b, "MKT3 DBShape B")
    _apply(key_a, product_id)

    db = SessionLocal()
    try:
        db.add(MarketplaceSubscription(tenant_id=id_a, product_id=product_id, status="pending"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            MarketplaceSubscription(
                tenant_id=id_b, product_id=product_id, status="pending", decided_by="admin:deadbeef"
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            MarketplaceSubscription(
                tenant_id=id_b, product_id=product_id, status="approved", decided_by="admin:deadbeef"
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            MarketplaceSubscription(tenant_id=id_b, product_id=product_id, status="pending")
        )
        db.commit()
        assert len(_rows_for(product_id)) == 2
    finally:
        db.close()


def test_a_subscription_whose_product_row_vanished_still_lists():
    """The degraded entry is graded on every engine; the row's own fate legitimately differs.

    PostgreSQL honours ``ondelete="CASCADE"`` so the subscription leaves with its product, while
    SQLite does not enforce foreign keys at all, so the detached row survives and has to list. The
    fallback copy is therefore asserted through ``subscription_entry`` directly, which both engines
    run, and only the row count is read per engine.
    """
    vendor = _vendor("mkt3-detached")
    product_id = _product(vendor)
    _publish(product_id, [{"audience": "all_tenants"}])
    tenant_key = "mkt3-detached-tenant-key"
    tenant_id = _tenant(tenant_key, "MKT3 Detached")
    _, created = _apply(tenant_key, product_id)

    db = SessionLocal()
    try:
        degraded = subscription_entry(db.get(MarketplaceSubscription, created["id"]), None)
        assert degraded["display_name"] == "(product removed)", degraded
        assert degraded["tenant_id"] == tenant_id, degraded
        assert degraded["model_name"] == "" and degraded["category"] == "" and degraded["currency"] == ""
        assert degraded["priced"] is False, degraded
        db.execute(text("DELETE FROM product_publications WHERE product_id = :p"), {"p": product_id})
        db.execute(text("DELETE FROM model_products WHERE id = :p"), {"p": product_id})
        db.commit()
    finally:
        db.close()

    rows = _rows_for(product_id)
    if settings.database_url.startswith("postgresql"):
        assert rows == [], "the product cascade takes the subscription row with it"
        assert [row for row in _mine(tenant_key) if row["id"] == created["id"]] == []
    else:
        assert [row.id for row in rows] == [created["id"]], "the subscription row itself stays"
        entry = next(row for row in _mine(tenant_key) if row["id"] == created["id"])
        assert entry["display_name"] == "(product removed)"
        assert entry["tenant_id"] == tenant_id
        assert entry["model_name"] == "" and entry["category"] == "" and entry["currency"] == ""
        assert entry["priced"] is False
