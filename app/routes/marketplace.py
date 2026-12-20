"""Marketplace catalog endpoints: admin product registry plus the two read-only listings.

Authorization reuses what already exists and adds no branch: the admin side calls
``require_admin`` and the tenant-scoped listing depends on ``get_tenant``, so the
administrator key still cannot read tenant-side routes. Only the anonymous listing is
public, and its payload comes from the field whitelist in ``app/marketplace.py``.
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.config import settings
from app.database import get_db
from app.marketplace import (
    MarketplaceError,
    QUOTA_PERIODS,
    apply_subscription,
    bare_model_name,
    catalog_entry,
    decide_subscription,
    delete_quota,
    offering_entry,
    quota_entry,
    quota_rows,
    subscription_entry,
    upsert_quota,
    usage_overview,
    visible_products,
)
from app.model_ref import ModelRefError, compose_model_ref, model_segments
from app.models import (
    MarketplaceSubscription,
    ModelProduct,
    ProductPublication,
    QuotaPolicy,
    Tenant,
    utcnow,
)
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
    QuotaPolicyOut,
    QuotaPolicyUpsert,
    SubscriptionCreate,
    SubscriptionDecision,
    SubscriptionOut,
    TenantUsageOut,
    UsageOverviewOut,
)
from app.security import api_key_hash

admin_router = APIRouter(prefix="/v1/admin/model-products", tags=["marketplace"])
admin_marketplace_router = APIRouter(prefix="/v1/admin/marketplace", tags=["marketplace"])
public_router = APIRouter(prefix="/v1/marketplace", tags=["marketplace"])

SUBSCRIPTION_STATUSES = (
    MarketplaceSubscription.STATUS_PENDING,
    MarketplaceSubscription.STATUS_APPROVED,
    MarketplaceSubscription.STATUS_REJECTED,
)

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
def read_products(request: Request, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    rows = db.query(ModelProduct).order_by(ModelProduct.created_at.asc(), ModelProduct.id.asc()).all()
    return [_out(db, row) for row in rows]


@admin_router.post("", response_model=ModelProductOut, status_code=201)
def create_product(
    request: Request,
    payload: ModelProductCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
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
def read_product(request: Request, product_id: str, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    return _out(db, _product_or_404(db, product_id))


@admin_router.patch("/{product_id}", response_model=ModelProductOut)
def update_product(
    request: Request,
    product_id: str,
    payload: ModelProductUpdate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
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
def delete_product(request: Request, product_id: str, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    row = _product_or_404(db, product_id)
    # The column carries ON DELETE CASCADE, but SQLite only honours it per connection when
    # foreign key enforcement is switched on, so the listing rows are removed here as well.
    db.query(ProductPublication).filter(ProductPublication.product_id == row.id).delete()
    db.delete(row)
    db.commit()
    audit("model_product_deleted", product_id=product_id)


@admin_router.get("/{product_id}/publications", response_model=list[PublicationOut])
def read_publications(
    request: Request,
    product_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    _product_or_404(db, product_id)
    return [_publication_out(row) for row in _publication_rows(db, product_id)]


@admin_router.put("/{product_id}/publications", response_model=list[PublicationOut])
def replace_publications(
    request: Request,
    product_id: str,
    payload: ProductPublicationsReplace,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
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


def _admin_principal() -> str:
    """A stable non-secret identifier for the administrator key that decides an application.

    The key itself must never reach a row, so the fingerprint of its hash is stored instead;
    it changes whenever the administrator key is rotated.
    """
    # ``require_admin`` has already compared against this key, so an unset value cannot reach here;
    # the ``or`` keeps a decision attributable rather than raising mid-write if that ever changes.
    return f"admin:{api_key_hash(settings.admin_api_key or '')[:12]}"


def _subscription_rows(db: Session, rows: list[MarketplaceSubscription]) -> list[dict[str, Any]]:
    products = {
        row.id: row
        for row in db.query(ModelProduct).filter(ModelProduct.id.in_({r.product_id for r in rows})).all()
    }
    return [subscription_entry(row, products.get(row.product_id)) for row in rows]


@public_router.post("/subscriptions", response_model=SubscriptionOut)
def create_subscription(
    payload: SubscriptionCreate,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    """Apply for one product; the caller's tenant comes from the key, never the body."""
    try:
        row, outcome = apply_subscription(
            db,
            tenant_id=tenant.id,
            product_id=payload.product_id,
            requested_reason=payload.requested_reason.strip(),
        )
    except MarketplaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    audit(
        f"marketplace_subscription_{outcome}",
        subscription_id=row.id,
        tenant_id=row.tenant_id,
        product_id=row.product_id,
        status=row.status,
    )
    return JSONResponse(
        status_code=201 if outcome == "created" else 200,
        content=jsonable_encoder(subscription_entry(row, db.get(ModelProduct, row.product_id))),
    )


@public_router.get("/subscriptions", response_model=list[SubscriptionOut])
def read_my_subscriptions(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    rows = (
        db.query(MarketplaceSubscription)
        .filter(MarketplaceSubscription.tenant_id == tenant.id)
        .order_by(MarketplaceSubscription.created_at.asc(), MarketplaceSubscription.id.asc())
        .all()
    )
    return _subscription_rows(db, rows)


@public_router.get("/usage", response_model=TenantUsageOut)
def read_my_usage(
    period: str = QuotaPolicy.PERIOD_DAY,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    """This tenant's own ledger reading: the current quota period plus the trailing 30 days.

    ``period`` selects which window the figures are metered on, the same one the admission gate compares
    the ceiling against. The tenant comes from the credential and never from an argument, so one key
    cannot read another tenant's cells; every figure comes from ``usage_overview``, the same aggregate
    the administrator board reads, narrowed to this tenant.
    """
    if period not in QUOTA_PERIODS:
        raise HTTPException(
            status_code=422,
            detail=f"'{period}' is not a quota period; use one of: {', '.join(QUOTA_PERIODS)}",
        )
    return TenantUsageOut(
        tenant_id=tenant.id,
        current=usage_overview(db, period=period, tenant_id=tenant.id),
        last_30_days=usage_overview(db, period=period, tenant_id=tenant.id, rolling_days=30),
    )


@admin_marketplace_router.get("/subscriptions", response_model=list[SubscriptionOut])
def read_subscriptions(
    request: Request,
    status: str | None = None,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    query = db.query(MarketplaceSubscription)
    if status is not None:
        if status not in SUBSCRIPTION_STATUSES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"'{status}' is not a subscription status; "
                    f"filter with one of: {', '.join(SUBSCRIPTION_STATUSES)}"
                ),
            )
        query = query.filter(MarketplaceSubscription.status == status)
    rows = query.order_by(
        MarketplaceSubscription.created_at.asc(), MarketplaceSubscription.id.asc()
    ).all()
    return _subscription_rows(db, rows)


@admin_marketplace_router.post("/subscriptions/{subscription_id}/decision", response_model=SubscriptionOut)
def decide_subscription_request(
    request: Request,
    subscription_id: str,
    payload: SubscriptionDecision,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    try:
        row = decide_subscription(
            db,
            subscription_id=subscription_id,
            decision=payload.decision,
            principal=_admin_principal(),
        )
    except MarketplaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    audit(
        "marketplace_subscription_decided",
        subscription_id=row.id,
        tenant_id=row.tenant_id,
        product_id=row.product_id,
        decision=row.status,
        decided_by=row.decided_by,
    )
    return subscription_entry(row, db.get(ModelProduct, row.product_id))


def _quota_entries(db: Session, rows: list[QuotaPolicy]) -> list[dict[str, Any]]:
    if not rows:
        return []
    products = {
        row.id: row
        for row in db.query(ModelProduct).filter(ModelProduct.id.in_({r.product_id for r in rows})).all()
    }
    return [quota_entry(row, products.get(row.product_id)) for row in rows]


@admin_marketplace_router.put("/quotas", response_model=QuotaPolicyOut)
def put_quota(
    request: Request,
    payload: QuotaPolicyUpsert,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """One ceiling per (tenant, product, period); a second write edits the row the first made."""
    require_admin(request, authorization)
    limits = {
        name: value
        for name, value in payload.model_dump(exclude_unset=True).items()
        if name.startswith("max_")
    }
    try:
        row, outcome = upsert_quota(
            db,
            tenant_id=payload.tenant_id,
            product_id=payload.product_id,
            period=payload.period,
            limits=limits,
        )
    except MarketplaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    audit(
        f"marketplace_quota_{outcome}",
        quota_policy_id=row.id,
        tenant_id=row.tenant_id,
        product_id=row.product_id,
        period=row.period,
        max_requests=row.max_requests,
        max_total_tokens=row.max_total_tokens,
        max_cost_minor_units=row.max_cost_minor_units,
    )
    entry = quota_entry(row, db.get(ModelProduct, row.product_id))
    return JSONResponse(status_code=201 if outcome == "created" else 200, content=jsonable_encoder(entry))


@admin_marketplace_router.get("/quotas", response_model=list[QuotaPolicyOut])
def read_quotas(
    request: Request,
    tenant_id: str | None = None,
    product_id: str | None = None,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    return _quota_entries(db, quota_rows(db, tenant_id=tenant_id, product_id=product_id))


@admin_marketplace_router.delete("/quotas", status_code=204)
def remove_quota(
    request: Request,
    tenant_id: str,
    product_id: str,
    period: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """Withdraw one ceiling; with no row left the window is open again for that dimension set."""
    require_admin(request, authorization)
    if period not in QUOTA_PERIODS:
        raise HTTPException(
            status_code=422,
            detail=f"'{period}' is not a quota period; use one of: {', '.join(QUOTA_PERIODS)}",
        )
    if not delete_quota(db, tenant_id=tenant_id, product_id=product_id, period=period):
        raise HTTPException(
            status_code=404,
            detail=(
                "no row in quota_policies caps tenant "
                f"'{tenant_id}' on product '{product_id}' for the '{period}' window"
            ),
        )
    audit(
        "marketplace_quota_deleted",
        tenant_id=tenant_id,
        product_id=product_id,
        period=period,
    )


@admin_marketplace_router.get("/usage-overview", response_model=UsageOverviewOut)
def read_usage_overview(
    request: Request,
    period: str = QuotaPolicy.PERIOD_DAY,
    product_id: str | None = None,
    tenant_id: str | None = None,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    """The administrator usage board: one cell per product and tenant inside one quota window.

    ``period`` selects the window a ceiling is metered on, so a board cell and the figure a refusal
    quoted are the same aggregate. ``product_id`` and ``tenant_id`` narrow the board without changing
    a figure: they select ledger rows, they do not re-derive them.
    """
    require_admin(request, authorization)
    if period not in QUOTA_PERIODS:
        raise HTTPException(
            status_code=422,
            detail=f"'{period}' is not a quota period; use one of: {', '.join(QUOTA_PERIODS)}",
        )
    return usage_overview(db, period=period, product_id=product_id, tenant_id=tenant_id)
