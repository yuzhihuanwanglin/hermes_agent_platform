"""Marketplace catalog: what a caller may see, and what the listing is allowed to say.

Two switches gate an entry: the product itself is enabled and it carries a publication for
that audience; the vendor row behind it must stay enabled too. The anonymous payload is
built from a field whitelist so a new column can never widen what the public listing leaks.
"""

from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.model_ref import model_segments
from app.models import ModelProduct, ModelProvider, ProductPublication

ANONYMOUS_FIELDS = (
    "id",
    "display_name",
    "summary",
    "category",
    "model_name",
    "context_window",
    "input_unit_price",
    "output_unit_price",
    "currency",
    "price_unit",
    "priced",
)

FORBIDDEN_LABELS = (
    "provider_id",
    "base_url",
    "api_key",
    "api_token",
    "runtime_provider_ref",
    "tenant_id",
    "model_ref",
)


def bare_model_name(product: ModelProduct) -> str:
    """The vendor's own model id, without the Hermes Provider segment the listing must not show."""
    _, bare = model_segments(product.model_ref, known_providers=frozenset({product.provider_id}))
    return bare


def visible_products(db: Session, *, tenant_id: str | None = None) -> list[ModelProduct]:
    """Products an audience can list: enabled product, enabled vendor, matching publication.

    ``tenant_id=None`` means an anonymous caller, who only ever sees ``all_tenants`` listings.
    """
    audience = ProductPublication.audience == ProductPublication.AUDIENCE_ALL
    if tenant_id:
        audience = or_(audience, ProductPublication.tenant_id == tenant_id)
    rows = (
        db.query(ModelProduct)
        .join(ModelProvider, ModelProvider.id == ModelProduct.provider_id)
        .join(ProductPublication, ProductPublication.product_id == ModelProduct.id)
        .filter(
            ModelProduct.enabled.is_(True),
            ModelProvider.enabled.is_(True),
            audience,
        )
        .order_by(ModelProduct.category.asc(), ModelProduct.display_name.asc(), ModelProduct.id.asc())
        .all()
    )
    ordered: dict[str, ModelProduct] = {}
    for row in rows:
        ordered.setdefault(row.id, row)
    return list(ordered.values())


def catalog_entry(product: ModelProduct) -> dict[str, Any]:
    """The whitelisted listing payload; keyed off ``ANONYMOUS_FIELDS`` so the two views cannot drift."""
    values = {
        "id": product.id,
        "display_name": product.display_name,
        "summary": product.summary or "",
        "category": product.category or "",
        "model_name": bare_model_name(product),
        "context_window": product.context_window,
        "input_unit_price": product.input_unit_price,
        "output_unit_price": product.output_unit_price,
        "currency": product.currency,
        "price_unit": product.price_unit,
        "priced": bool(product.priced),
    }
    return {key: values[key] for key in ANONYMOUS_FIELDS}


def offering_entry(product: ModelProduct, tenant_scoped: bool) -> dict[str, Any]:
    """The tenant listing adds one fact: whether this entry exists for this tenant only."""
    entry = catalog_entry(product)
    entry["published_to"] = "tenant" if tenant_scoped else ProductPublication.AUDIENCE_ALL
    return entry
