"""Marketplace catalog endpoints: admin product registry plus the two read-only listings.

Authorization reuses what already exists and adds no branch: the admin side calls
``require_admin`` and the tenant-scoped listing depends on ``get_tenant``, so the
administrator key still cannot read tenant-side routes. Only the anonymous listing is
public, and its payload comes from the field whitelist in ``app/marketplace.py``.
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.marketplace import bare_model_name, catalog_entry, offering_entry, visible_products
from app.model_ref import ModelRefError, compose_model_ref, model_segments
from app.models import ModelProduct, ModelProvider, ProductPublication, Tenant, utcnow
from app.observability import audit
from app.providers import (
    ModelProviderError,
    effective_models,
    known_provider_labels,
    resolve_provider_for_write,
)
from app.routes.admin import require_admin
from app.schemas import (
    ModelProductCreate,
    ModelProductOut,
    ModelProductUpdate,
    ProductPublicationsReplace,
    PublicationOut,
)

admin_router = APIRouter(prefix="/v1/admin/model-products", tags=["marketplace"])
public_router = APIRouter(prefix="/v1/marketplace", tags=["marketplace"])

ANONYMOUS_VISIBILITY_RULE = "listed here means: product enabled + vendor enabled + published to all tenants"
TENANT_VISIBILITY_RULE = (
    "listed here means: product enabled + vendor enabled + published to all tenants or published to your tenant"
)


def _publication_rows(db: Session, product_id: str) -> list[ProductPublication]:
    return (
        db.query(ProductPublication)
        .filter(ProductPublication.product_id == product_id)
        .order_by(ProductPublication.audience.asc(), ProductPublication.tenant_id.asc())
        .all()
    )


def _publication_out(row: ProductPublication) -> dict[str, Any]:
    return {"audience": row.audience, "tenant_id": row.tenant_id, "created_at": row.created_at}


def _out(db: Session, product: ModelProduct) -> dict[str, Any]:
    return {
        "id": product.id,
        "provider_id": product.provider_id,
        "model_ref": product.model_ref,
        "model_name": bare_model_name(product),
        "display_name": product.display_name,
        "summary": product.summary or "",
        "category": product.category or "",
        "context_window": product.context_window,
        "input_unit_price": product.input_unit_price,
        "output_unit_price": product.output_unit_price,
        "currency": product.currency,
        "price_unit": product.price_unit,
        "priced": bool(product.priced),
        "enabled": bool(product.enabled),
        "publications": [_publication_out(row) for row in _publication_rows(db, product.id)],
        "created_at": product.created_at,
        "updated_at": product.updated_at,
    }


def _product_or_404(db: Session, product_id: str) -> ModelProduct:
    row = db.get(ModelProduct, product_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"No model product '{product_id}'")
    return row


@admin_router.get("", response_model=list[ModelProductOut])
def read_products(db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(authorization)
    rows = db.query(ModelProduct).order_by(ModelProduct.created_at.asc(), ModelProduct.id.asc()).all()
    return [_out(db, row) for row in rows]


@admin_router.post("", response_model=ModelProductOut, status_code=201)
def create_product(
    payload: ModelProductCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(authorization)
    try:
        provider = resolve_provider_for_write(db, payload.provider_id)
    except ModelProviderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not provider.enabled:
        raise HTTPException(
            status_code=422,
            detail=f"provider '{provider.id}' is disabled; enable it before listing a product",
        )
    try:
        ref = compose_model_ref(provider.id, payload.model_ref, known_providers=known_provider_labels(db))
    except ModelRefError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    bare = model_segments(ref, known_providers=frozenset({provider.id}))[1]
    declared = effective_models(provider)
    if declared and bare not in declared and ref not in declared:
        raise HTTPException(
            status_code=422,
            detail=(
                f"model '{bare}' is not declared by provider '{provider.id}' "
                f"(that provider declares {len(declared)} model(s): {', '.join(declared)}); "
                "declare it on the provider or list a declared model"
            ),
        )
    duplicate = (
        db.query(ModelProduct)
        .filter(ModelProduct.provider_id == provider.id, ModelProduct.model_ref == ref)
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail=f"provider '{provider.id}' already has product '{duplicate.id}' for '{ref}'",
        )

    row = ModelProduct(
        provider_id=provider.id,
        model_ref=ref,
        display_name=payload.display_name.strip(),
        summary=payload.summary.strip(),
        category=payload.category.strip(),
        context_window=payload.context_window,
        input_unit_price=payload.input_unit_price,
        output_unit_price=payload.output_unit_price,
        currency=payload.currency.strip().upper(),
        price_unit=payload.price_unit,
        enabled=payload.enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(
        "model_product_created",
        product_id=row.id,
        provider_id=row.provider_id,
        model_ref=row.model_ref,
        priced=bool(row.priced),
    )
    return _out(db, row)


@admin_router.get("/{product_id}", response_model=ModelProductOut)
def read_product(product_id: str, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(authorization)
    return _out(db, _product_or_404(db, product_id))


@admin_router.patch("/{product_id}", response_model=ModelProductOut)
def update_product(
    product_id: str,
    payload: ModelProductUpdate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(authorization)
    row = _product_or_404(db, product_id)
    fields = payload.model_dump(exclude_unset=True)

    for name in ("display_name", "summary", "category"):
        if fields.get(name) is not None:
            setattr(row, name, str(fields[name]).strip())
    for name in ("context_window", "input_unit_price", "output_unit_price", "price_unit", "enabled"):
        if name in fields and fields[name] is not None:
            setattr(row, name, fields[name])
    if fields.get("currency"):
        row.currency = str(fields["currency"]).strip().upper()
    if payload.clear_input_price:
        row.input_unit_price = None
    if payload.clear_output_price:
        row.output_unit_price = None

    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    audit("model_product_updated", product_id=row.id, changed_fields=sorted(fields))
    return _out(db, row)


@admin_router.delete("/{product_id}", status_code=204)
def delete_product(product_id: str, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(authorization)
    row = _product_or_404(db, product_id)
    # The column carries ON DELETE CASCADE, but SQLite only honours it per connection when
    # foreign key enforcement is switched on, so the listing rows are removed here as well.
    db.query(ProductPublication).filter(ProductPublication.product_id == row.id).delete()
    db.delete(row)
    db.commit()
    audit("model_product_deleted", product_id=product_id)


@admin_router.get("/{product_id}/publications", response_model=list[PublicationOut])
def read_publications(
    product_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(authorization)
    _product_or_404(db, product_id)
    return [_publication_out(row) for row in _publication_rows(db, product_id)]


@admin_router.put("/{product_id}/publications", response_model=list[PublicationOut])
def replace_publications(
    product_id: str,
    payload: ProductPublicationsReplace,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(authorization)
    product = _product_or_404(db, product_id)

    wanted: list[tuple[str, str | None]] = []
    for target in payload.targets:
        audience = target.audience
        tenant_id = (target.tenant_id or "").strip() or None
        if audience == ProductPublication.AUDIENCE_TENANT:
            if db.get(Tenant, tenant_id) is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"tenant '{tenant_id}' is not a row in tenants, so it cannot be published to",
                )
        if (audience, tenant_id) in wanted:
            raise HTTPException(status_code=422, detail="duplicate publication target in one request")
        wanted.append((audience, tenant_id))

    db.query(ProductPublication).filter(ProductPublication.product_id == product.id).delete()
    for audience, tenant_id in wanted:
        db.add(ProductPublication(product_id=product.id, audience=audience, tenant_id=tenant_id))
    db.commit()
    audit(
        "model_product_publications_replaced",
        product_id=product.id,
        audience_count=len(wanted),
        all_tenants=any(audience == ProductPublication.AUDIENCE_ALL for audience, _ in wanted),
    )
    return [_publication_out(row) for row in _publication_rows(db, product.id)]


@public_router.get("/catalog")
def anonymous_catalog(db: Session = Depends(get_db)):
    products = visible_products(db)
    return {"data": [catalog_entry(row) for row in products], "count": len(products), "visibility_rule": ANONYMOUS_VISIBILITY_RULE}


@public_router.get("/offerings")
def tenant_offerings(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    products = visible_products(db, tenant_id=tenant.id)
    tenant_scoped = {
        row.product_id
        for row in db.query(ProductPublication)
        .filter(ProductPublication.tenant_id == tenant.id)
        .all()
    }
    return {
        "data": [offering_entry(row, row.id in tenant_scoped) for row in products],
        "count": len(products),
        "visibility_rule": TENANT_VISIBILITY_RULE,
    }
