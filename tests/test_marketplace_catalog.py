"""Marketplace catalog tests: two gates decide a listing and the anonymous payload stays a whitelist."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.main import app
from app.marketplace import ANONYMOUS_FIELDS, FORBIDDEN_LABELS
from app.models import ProductPublication

client = TestClient(app)
ADMIN = {"Authorization": "Bearer change-me"}
PROBE_MODEL = "gpt-4o-mini"


def _tenant(api_key: str, name: str) -> str:
    created = client.post(
        "/v1/admin/tenants",
        headers=ADMIN,
        json={"name": name, "api_key": api_key, "concurrency_limit": 5},
    )
    assert created.status_code == 201
    return created.json()["id"]


def _vendor(provider_id: str, models: list[str] | None = None, *, enabled: bool = True) -> SimpleNamespace:
    created = client.post(
        "/v1/admin/model-providers",
        headers=ADMIN,
        json={
            "id": provider_id,
            "name": f"{provider_id} 内部名",
            "base_url": "http://vendor.invalid:8099/v1",
            "models": models if models is not None else [PROBE_MODEL],
            "enabled": enabled,
        },
    )
    assert created.status_code == 201, created.text
    return SimpleNamespace(id=created.json()["id"], base_url=created.json()["base_url"])


def _product(provider_id: str, model_ref: str = PROBE_MODEL, **overrides) -> str:
    body = {
        "provider_id": provider_id,
        "model_ref": model_ref,
        "display_name": f"探针型号 {model_ref}",
        "summary": "探针产品，仅用于目录判定",
        "category": "probe",
        "context_window": 8192,
        "input_unit_price": 125,
        "output_unit_price": 500,
        "currency": "USD",
        "price_unit": 1000000,
    }
    body.update(overrides)
    created = client.post("/v1/admin/model-products", headers=ADMIN, json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _publish(product_id: str, targets: list[dict]) -> list[dict]:
    response = client.put(
        f"/v1/admin/model-products/{product_id}/publications",
        headers=ADMIN,
        json={"targets": targets},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _catalog_ids() -> tuple[set[str], dict]:
    response = client.get("/v1/marketplace/catalog")
    assert response.status_code == 200
    payload = response.json()
    return {entry["id"] for entry in payload["data"]}, payload


def _offerings_ids(api_key: str) -> tuple[set[str], dict]:
    response = client.get("/v1/marketplace/offerings", headers={"Authorization": f"Bearer {api_key}"})
    assert response.status_code == 200
    payload = response.json()
    return {entry["id"] for entry in payload["data"]}, payload


def _publication_rows(product_id: str) -> list[ProductPublication]:
    db = SessionLocal()
    try:
        return db.query(ProductPublication).filter(ProductPublication.product_id == product_id).all()
    finally:
        db.close()


def test_admin_lifecycle_books_namespaced_ref_and_edits_price():
    vendor = _vendor("mkt2-lifecycle")
    product_id = _product(vendor.id)

    detail = client.get(f"/v1/admin/model-products/{product_id}", headers=ADMIN)
    assert detail.status_code == 200
    row = detail.json()
    assert row["model_ref"] == f"{vendor.id}/{PROBE_MODEL}"
    assert row["model_name"] == PROBE_MODEL
    assert row["priced"] is True
    assert row["publications"] == []
    assert row["enabled"] is True
    assert row["provider_id"] == vendor.id

    listing = client.get("/v1/admin/model-products", headers=ADMIN)
    assert product_id in {item["id"] for item in listing.json()}

    patched = client.patch(
        f"/v1/admin/model-products/{product_id}",
        headers=ADMIN,
        json={"clear_input_price": True, "output_unit_price": 0},
    )
    assert patched.status_code == 200
    after = patched.json()
    assert after["input_unit_price"] is None
    assert after["output_unit_price"] == 0
    assert after["priced"] is True

    unpriced = client.patch(
        f"/v1/admin/model-products/{product_id}",
        headers=ADMIN,
        json={"clear_output_price": True},
    )
    assert unpriced.json()["priced"] is False

    assert client.delete(f"/v1/admin/model-products/{product_id}", headers=ADMIN).status_code == 204
    assert client.get(f"/v1/admin/model-products/{product_id}", headers=ADMIN).status_code == 404


def test_product_registration_names_every_missing_precondition():
    vendor = _vendor("mkt2-guards")

    unknown = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={"provider_id": "mkt2-nope", "model_ref": PROBE_MODEL, "display_name": "x"},
    )
    assert unknown.status_code == 422
    assert "mkt2-nope" in unknown.json()["detail"]

    undeclared = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={"provider_id": vendor.id, "model_ref": "not-declared-here", "display_name": "x"},
    )
    assert undeclared.status_code == 422
    detail = undeclared.json()["detail"]
    assert "not-declared-here" in detail and vendor.id in detail and "1 model" in detail

    disabled_vendor = _vendor("mkt2-off", enabled=False)
    off = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={"provider_id": disabled_vendor.id, "model_ref": PROBE_MODEL, "display_name": "x"},
    )
    assert off.status_code == 422
    assert "disabled" in off.json()["detail"]

    empty_display = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={"provider_id": vendor.id, "model_ref": PROBE_MODEL, "display_name": ""},
    )
    assert empty_display.status_code == 422


def test_second_product_for_the_same_vendor_and_model_is_refused():
    vendor = _vendor("mkt2-dup")
    first = _product(vendor.id)
    again = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={"provider_id": vendor.id, "model_ref": PROBE_MODEL, "display_name": "重复登记"},
    )
    assert again.status_code == 409
    assert first in again.json()["detail"]

    same_model_other_vendor = _vendor("mkt2-dup-b")
    other = client.post(
        "/v1/admin/model-products",
        headers=ADMIN,
        json={"provider_id": same_model_other_vendor.id, "model_ref": PROBE_MODEL, "display_name": "同型号另一厂商"},
    )
    assert other.status_code == 201


def test_catalog_requires_both_gates_and_reopening_them_restores_the_entry():
    vendor = _vendor("mkt2-gates", models=[PROBE_MODEL, "probe-second-model"])
    published = _product(vendor.id, display_name="已发布")

    ids, payload = _catalog_ids()
    assert published not in ids
    assert payload["visibility_rule"]

    _publish(published, [{"audience": "all_tenants"}])
    ids, _ = _catalog_ids()
    assert published in ids

    # The second product is registered against a different model so it can exist unpublished.
    silent_id = _product(vendor.id, model_ref="probe-second-model", display_name="未发布")
    ids, _ = _catalog_ids()
    assert silent_id not in ids and published in ids

    off = client.patch(f"/v1/admin/model-products/{published}", headers=ADMIN, json={"enabled": False})
    assert off.status_code == 200
    ids, _ = _catalog_ids()
    assert published not in ids

    client.patch(f"/v1/admin/model-products/{published}", headers=ADMIN, json={"enabled": True})
    ids, _ = _catalog_ids()
    assert published in ids

    off_vendor = client.patch(f"/v1/admin/model-providers/{vendor.id}", headers=ADMIN, json={"enabled": False})
    assert off_vendor.status_code == 200
    ids, _ = _catalog_ids()
    assert published not in ids


def test_anonymous_payload_is_a_field_whitelist_without_vendor_internals():
    vendor = _vendor("mkt2-whitelist", models=[PROBE_MODEL])
    product_id = _product(vendor.id)
    _publish(product_id, [{"audience": "all_tenants"}])

    ids, payload = _catalog_ids()
    entry = next(item for item in payload["data"] if item["id"] == product_id)
    assert set(entry) == set(ANONYMOUS_FIELDS)
    assert entry["model_name"] == PROBE_MODEL
    assert entry["priced"] is True

    body = json.dumps(payload, ensure_ascii=False)
    for label in FORBIDDEN_LABELS:
        assert f'"{label}"' not in body, f"anonymous catalog leaked the field name {label}"
    assert vendor.id not in body, "anonymous catalog leaked the internal provider id"
    assert vendor.base_url not in body, "anonymous catalog leaked the vendor base_url"


def test_tenant_offerings_add_private_listings_and_keep_the_two_entry_split():
    tenant_a_key = "mkt2-tenant-a-key"
    tenant_b_key = "mkt2-tenant-b-key"
    tenant_a = _tenant(tenant_a_key, "MKT2 Tenant A")
    _tenant(tenant_b_key, "MKT2 Tenant B")

    vendor = _vendor("mkt2-audience", models=[PROBE_MODEL, "probe-private-model"])
    public_product = _product(vendor.id, display_name="全体可见")
    private_product = _product(vendor.id, model_ref="probe-private-model", display_name="指定租户可见")
    _publish(public_product, [{"audience": "all_tenants"}])
    _publish(private_product, [{"audience": "tenant", "tenant_id": tenant_a}])

    ids, payload = _offerings_ids(tenant_a_key)
    assert {public_product, private_product} <= ids
    kinds = {entry["id"]: entry["published_to"] for entry in payload["data"] if entry["id"] in ids}
    assert kinds[private_product] == "tenant"
    assert kinds[public_product] == "all_tenants"

    other_ids, _ = _offerings_ids(tenant_b_key)
    assert private_product not in other_ids and public_product in other_ids

    anonymous_ids, _ = _catalog_ids()
    assert private_product not in anonymous_ids
    assert public_product in anonymous_ids

    anonymous_missing = client.get("/v1/marketplace/offerings")
    assert anonymous_missing.status_code == 401
    as_admin = client.get("/v1/marketplace/offerings", headers=ADMIN)
    assert as_admin.status_code == 403


def test_publication_writes_name_the_bad_input_and_empty_set_closes_the_listing():
    vendor = _vendor("mkt2-publish")
    product_id = _product(vendor.id)

    unknown_tenant = client.put(
        f"/v1/admin/model-products/{product_id}/publications",
        headers=ADMIN,
        json={"targets": [{"audience": "tenant", "tenant_id": "00000000-0000-0000-0000-000000000000"}]},
    )
    assert unknown_tenant.status_code == 422
    assert "00000000-0000-0000-0000-000000000000" in unknown_tenant.json()["detail"]

    missing_tenant_id = client.put(
        f"/v1/admin/model-products/{product_id}/publications",
        headers=ADMIN,
        json={"targets": [{"audience": "tenant"}]},
    )
    assert missing_tenant_id.status_code == 422

    stray_tenant_id = client.put(
        f"/v1/admin/model-products/{product_id}/publications",
        headers=ADMIN,
        json={"targets": [{"audience": "all_tenants", "tenant_id": _tenant("mkt2-stray-tenant-key", "MKT2 Stray")}]},
    )
    assert stray_tenant_id.status_code == 422

    duplicated = client.put(
        f"/v1/admin/model-products/{product_id}/publications",
        headers=ADMIN,
        json={"targets": [{"audience": "all_tenants"}, {"audience": "all_tenants"}]},
    )
    assert duplicated.status_code == 422

    tenant_id = _tenant("mkt2-publish-tenant-key", "MKT2 Publish Tenant")
    first = _publish(product_id, [{"audience": "all_tenants"}, {"audience": "tenant", "tenant_id": tenant_id}])
    assert sorted(row["audience"] for row in first) == ["all_tenants", "tenant"]
    ids, _ = _catalog_ids()
    assert product_id in ids

    cleared = client.put(
        f"/v1/admin/model-products/{product_id}/publications",
        headers=ADMIN,
        json={"targets": []},
    )
    assert cleared.json() == []
    ids, _ = _catalog_ids()
    assert product_id not in ids
    assert _publication_rows(product_id) == []


def test_publication_uniqueness_is_enforced_per_audience():
    vendor = _vendor("mkt2-unique")
    product_id = _product(vendor.id)
    tenant_id = _tenant("mkt2-unique-tenant-key", "MKT2 Unique Tenant")
    _publish(product_id, [{"audience": "all_tenants"}, {"audience": "tenant", "tenant_id": tenant_id}])

    db = SessionLocal()
    try:
        db.add(ProductPublication(product_id=product_id, audience="all_tenants", tenant_id=None))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        db.add(ProductPublication(product_id=product_id, audience="tenant", tenant_id=tenant_id))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        other_tenant = _tenant("mkt2-unique-other-key", "MKT2 Unique Other")
        db.add(ProductPublication(product_id=product_id, audience="tenant", tenant_id=other_tenant))
        db.commit()
        assert len(_publication_rows(product_id)) == 3
    finally:
        db.close()


def test_vendor_delete_is_refused_while_a_product_references_it():
    vendor = _vendor("mkt2-restrict")
    _product(vendor.id)

    blocked = client.delete(f"/v1/admin/model-providers/{vendor.id}", headers=ADMIN)
    assert blocked.status_code == 409
    assert "1 marketplace product" in blocked.json()["detail"]

    product_id = next(item["id"] for item in client.get("/v1/admin/model-products", headers=ADMIN).json()
                      if item["provider_id"] == vendor.id)
    _publish(product_id, [{"audience": "all_tenants"}])
    assert client.delete(f"/v1/admin/model-products/{product_id}", headers=ADMIN).status_code == 204
    assert _publication_rows(product_id) == []
    assert client.delete(f"/v1/admin/model-providers/{vendor.id}", headers=ADMIN).status_code == 204


def test_unpriced_product_never_reads_back_as_free():
    vendor = _vendor("mkt2-price")
    product_id = _product(vendor.id, input_unit_price=None, output_unit_price=None)
    _publish(product_id, [{"audience": "all_tenants"}])

    ids, payload = _catalog_ids()
    entry = next(item for item in payload["data"] if item["id"] == product_id)
    assert entry["priced"] is False
    assert entry["input_unit_price"] is None and entry["output_unit_price"] is None
    assert entry["currency"] == "USD" and entry["price_unit"] == 1000000

    zeroed = client.patch(f"/v1/admin/model-products/{product_id}", headers=ADMIN, json={"input_unit_price": 0})
    assert zeroed.json()["input_unit_price"] == 0 and zeroed.json()["priced"] is True


def test_admin_products_endpoints_reject_missing_and_bad_keys():
    missing_key = client.get("/v1/admin/model-products")
    assert missing_key.status_code == 401
    bad_key = client.get("/v1/admin/model-products", headers={"Authorization": "Bearer wrong-key"})
    assert bad_key.status_code == 401
    assert client.get("/v1/admin/model-products/nope", headers=ADMIN).status_code == 404
    assert client.put("/v1/admin/model-products/nope/publications", headers=ADMIN, json={"targets": []}).status_code == 404
    assert client.delete("/v1/admin/model-products/nope", headers=ADMIN).status_code == 404
    assert client.patch("/v1/admin/model-products/nope", headers=ADMIN, json={"enabled": False}).status_code == 404
