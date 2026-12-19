"""Marketplace rules in one place: what a caller may see, what it may call, and what it costs.

Two switches gate an entry: the product itself is enabled and it carries a publication for
that audience; the vendor row behind it must stay enabled too. The anonymous payload is
built from a field whitelist so a new column can never widen what the public listing leaks.
The same visibility rule then decides which calls the subscription and quota gate covers: a
model no listing points at is not judged here at all, so the platform's existing paths keep
behaving as they did.
"""

from calendar import monthrange
from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Any

from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.model_ref import model_segments
from app.models import (
    MarketplaceSubscription,
    ModelProduct,
    ModelProvider,
    ProductPublication,
    QuotaPolicy,
    Task,
    Tenant,
    UsageEvent,
    utcnow,
)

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


def bare_call_name(provider_id: str, model_ref: str) -> str:
    """The vendor's own model id for a call, with that vendor's own namespace segment removed."""
    return model_segments(model_ref, known_providers=frozenset({provider_id}))[1]


def bare_model_name(product: ModelProduct) -> str:
    """The vendor's own model id, without the Hermes Provider segment the listing must not show."""
    return bare_call_name(product.provider_id, product.model_ref)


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


class MarketplaceError(Exception):
    """A subscription rule refusal, carrying the status the route must answer with."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def application_gates(db: Session, product_id: str, tenant_id: str) -> list[str]:
    """Names of every gate a fresh application fails; empty means the product is open to apply."""
    product = db.get(ModelProduct, product_id)
    if product is None:
        return [f"product '{product_id}' is not a row in model_products, so nothing can be applied for"]
    problems: list[str] = []
    if not product.enabled:
        problems.append(f"product '{product.id}' is not enabled, so it cannot be applied for")
    provider = db.get(ModelProvider, product.provider_id)
    if provider is None:
        problems.append(f"provider '{product.provider_id}' behind product '{product.id}' is missing")
    elif not provider.enabled:
        problems.append(f"provider '{provider.id}' is disabled, so its products cannot be applied for")
    published = (
        db.query(ProductPublication)
        .filter(
            ProductPublication.product_id == product.id,
            or_(
                ProductPublication.audience == ProductPublication.AUDIENCE_ALL,
                ProductPublication.tenant_id == tenant_id,
            ),
        )
        .first()
    )
    if published is None:
        problems.append(f"product '{product.id}' is published neither to all tenants nor to your tenant")
    return problems


def apply_subscription(
    db: Session, *, tenant_id: str, product_id: str, requested_reason: str
) -> tuple[MarketplaceSubscription, str]:
    """One row per (tenant, product): an existing pair is returned as it stands.

    The pair is checked before the visibility gates on purpose: a decision already recorded
    for this pair stays reportable even after the product is pulled from the shelf.
    """
    existing = (
        db.query(MarketplaceSubscription)
        .filter(
            MarketplaceSubscription.tenant_id == tenant_id,
            MarketplaceSubscription.product_id == product_id,
        )
        .first()
    )
    if existing is not None:
        if existing.status != MarketplaceSubscription.STATUS_REJECTED:
            return existing, "reused"
        existing.status = MarketplaceSubscription.STATUS_PENDING
        existing.requested_reason = requested_reason
        existing.decided_by = None
        existing.decided_at = None
        existing.updated_at = utcnow()
        db.commit()
        db.refresh(existing)
        return existing, "reopened"

    problems = application_gates(db, product_id, tenant_id)
    if problems:
        raise MarketplaceError(422, "; ".join(problems))
    row = MarketplaceSubscription(
        tenant_id=tenant_id,
        product_id=product_id,
        status=MarketplaceSubscription.STATUS_PENDING,
        requested_reason=requested_reason,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, "created"


def decide_subscription(
    db: Session, *, subscription_id: str, decision: str, principal: str
) -> MarketplaceSubscription:
    """Approve or reject a still-pending application; a decided one is never re-decided."""
    row = db.get(MarketplaceSubscription, subscription_id)
    if row is None:
        raise MarketplaceError(404, f"No marketplace subscription '{subscription_id}'")
    if row.status != MarketplaceSubscription.STATUS_PENDING:
        raise MarketplaceError(
            409,
            f"subscription '{row.id}' was already decided as '{row.status}'"
            f" by '{row.decided_by}'; only a pending application can be decided",
        )
    row.status = (
        MarketplaceSubscription.STATUS_APPROVED
        if decision == "approve"
        else MarketplaceSubscription.STATUS_REJECTED
    )
    row.decided_by = principal
    row.decided_at = utcnow()
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return row


def subscription_entry(row: MarketplaceSubscription, product: ModelProduct | None) -> dict[str, Any]:
    """The shared payload for both audiences; product copy is read from the product row only."""
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "product_id": row.product_id,
        "status": row.status,
        "requested_reason": row.requested_reason or "",
        "decided_by": row.decided_by,
        "decided_at": row.decided_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "display_name": product.display_name if product else "(product removed)",
        "model_name": bare_model_name(product) if product else "",
        "category": product.category if product else "",
        "currency": product.currency if product else "",
        "priced": bool(product.priced) if product else False,
    }


QUOTA_PERIODS = (QuotaPolicy.PERIOD_DAY, QuotaPolicy.PERIOD_MONTH)

# Each capped dimension names the unit it counts, so a refusal can state what the reading means
# instead of leaving a bare number behind.
LIMIT_UNITS = {
    "max_requests": "request(s)",
    "max_total_tokens": "token(s)",
    "max_cost_minor_units": "minor currency unit(s)",
}


def matches_call(product: ModelProduct, provider_id: str, model_ref: str) -> bool:
    """Whether a product row names exactly this vendor and model, namespaces aside."""
    return product.provider_id == provider_id and bare_model_name(product) == bare_call_name(
        provider_id, model_ref
    )


def product_by_call(db: Session, *, provider_id: str, model_ref: str) -> ModelProduct | None:
    """The product row this call is, whoever is allowed to see it.

    The ledger uses this: a call that already happened stays attributed even if the product is
    pulled from the shelf afterwards, so unpublishing never erases a window reading.
    """
    for product in db.query(ModelProduct).filter(ModelProduct.provider_id == provider_id).all():
        if matches_call(product, provider_id, model_ref):
            return product
    return None


def product_for_call(
    db: Session, *, tenant_id: str, provider_id: str, model_ref: str
) -> ModelProduct | None:
    """The listed product this call maps to, or None when no listing covers it.

    The visibility half of the test goes through ``visible_products`` so the catalog and the
    gate cannot drift: a call is judged only against a product that is enabled, whose vendor is
    enabled, and that is published to this tenant. ``model_products`` is unique on
    (provider, model), so one call matches at most one row.
    """
    for product in visible_products(db, tenant_id=tenant_id):
        if matches_call(product, provider_id, model_ref):
            return product
    return None


def cost_for_call(product: ModelProduct, input_tokens: int, output_tokens: int) -> int | None:
    """Minor currency units one call costs, or None when the product carries no complete price.

    A missing unit price makes the figure unknown rather than cheap, and the number is frozen
    into the ledger row at booking time so a later price change cannot rewrite history. Rounding
    goes upward: a fractional answer booked as zero would let a cost ceiling never trip.
    """
    if product.input_unit_price is None or product.output_unit_price is None:
        return None
    unit = product.price_unit if product.price_unit and product.price_unit > 0 else 1
    raw = max(0, input_tokens) * product.input_unit_price + max(0, output_tokens) * product.output_unit_price
    return (raw + unit - 1) // unit if raw else 0


def window_bounds(period: str, now: datetime | None = None) -> tuple[datetime, datetime, str]:
    """The calendar day or month holding ``now``, as naive-UTC bounds plus a readable label.

    ``usage_events.created_at`` is written as naive UTC, so each local boundary is converted
    back before any comparison; the label stays in the host's own clock because that is the
    window an operator reads in a refusal.
    """
    if period not in QUOTA_PERIODS:
        raise MarketplaceError(
            422,
            f"'{period}' is not a quota period; use one of: {', '.join(QUOTA_PERIODS)}",
        )
    reference = now if now is not None else utcnow()
    moment = (reference if reference.tzinfo else reference.replace(tzinfo=timezone.utc)).astimezone()
    if period == QuotaPolicy.PERIOD_DAY:
        first = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        last = first + timedelta(days=1)
    else:
        first = moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last = first + timedelta(days=monthrange(first.year, first.month)[1])
    offset = moment.strftime("%z")
    label = (
        f"{first:%Y-%m-%d %H:%M} to {last:%Y-%m-%d %H:%M} UTC{offset[:3]}:{offset[3:]}"
    )
    return (
        first.astimezone(timezone.utc).replace(tzinfo=None),
        last.astimezone(timezone.utc).replace(tzinfo=None),
        label,
    )


ADMISSION_PRODUCT_KEY = "marketplace_product_id"
OPEN_CALL_STATUSES = ("queued", "running")


def open_calls_in_window(
    db: Session, *, tenant_id: str, product_id: str, start: datetime, end: datetime
) -> int:
    """Calls already admitted but not yet in the ledger: task rows still queued or running.

    The ledger only learns a call when it finishes, so a ceiling read against booked rows alone
    lets any number of concurrent calls through before the first one lands. The task routes stamp
    the judged product into ``config_snapshot`` at admission, which is what ties an in-flight row
    back to this product without a second attribution rule living here.
    """
    snapshots = db.query(Task.config_snapshot).filter(
        Task.tenant_id == tenant_id,
        Task.status.in_(OPEN_CALL_STATUSES),
        Task.created_at >= start,
        Task.created_at < end,
    ).all()
    return sum(
        1
        for (snapshot,) in snapshots
        if isinstance(snapshot, dict) and snapshot.get(ADMISSION_PRODUCT_KEY) == product_id
    )


def usage_in_window(
    db: Session,
    *,
    tenant_id: str,
    product: ModelProduct,
    period: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """What the window holds for one tenant and product: booked rows plus admitted calls.

    ``requests`` is what ``usage_events`` already shows and ``open_calls`` what is in flight;
    ``requests_counted`` is the pair added together, which is the figure the request ceiling is
    compared against. The token and cost dimensions read booked rows only, because an in-flight
    call has not reported usage yet and a guessed figure would book a number the vendor never
    sent. ``events_without_cost`` counts rows whose cost was never booked, so an aggregate that
    reads low because of unpriced history is visible instead of silent.
    """
    start, end, label = window_bounds(period, now)
    requests, tokens, cost, uncosted = (
        db.query(
            func.count(UsageEvent.id),
            func.coalesce(func.sum(UsageEvent.total_tokens), 0),
            func.coalesce(func.sum(UsageEvent.cost_minor_units), 0),
            func.sum(case((UsageEvent.cost_minor_units.is_(None), 1), else_=0)),
        )
        .filter(
            UsageEvent.tenant_id == tenant_id,
            UsageEvent.product_id == product.id,
            UsageEvent.created_at >= start,
            UsageEvent.created_at < end,
        )
        .one()
    )
    booked = int(requests or 0)
    open_calls = open_calls_in_window(
        db, tenant_id=tenant_id, product_id=product.id, start=start, end=end
    )
    return {
        "period": period,
        "window_start": start,
        "window_end": end,
        "window_label": label,
        "requests": booked,
        "open_calls": open_calls,
        "requests_counted": booked + open_calls,
        "total_tokens": int(tokens or 0),
        "cost_minor_units": int(cost or 0),
        "events_without_cost": int(uncosted or 0),
    }


def quota_rows(
    db: Session, *, tenant_id: str | None = None, product_id: str | None = None
) -> list[QuotaPolicy]:
    query = db.query(QuotaPolicy)
    if tenant_id is not None:
        query = query.filter(QuotaPolicy.tenant_id == tenant_id)
    if product_id is not None:
        query = query.filter(QuotaPolicy.product_id == product_id)
    return query.order_by(QuotaPolicy.tenant_id.asc(), QuotaPolicy.product_id.asc(),
                         QuotaPolicy.period.asc(), QuotaPolicy.id.asc()).all()


def _quota_target_or_422(db: Session, tenant_id: str, product_id: str, period: str) -> ModelProduct:
    if period not in QUOTA_PERIODS:
        raise MarketplaceError(
            422,
            f"'{period}' is not a quota period; use one of: {', '.join(QUOTA_PERIODS)}",
        )
    if db.get(Tenant, tenant_id) is None:
        raise MarketplaceError(
            422, f"tenant '{tenant_id}' is not a row in tenants, so no quota can be set for it"
        )
    product = db.get(ModelProduct, product_id)
    if product is None:
        raise MarketplaceError(
            422,
            f"product '{product_id}' is not a row in model_products, so no quota can be set for it",
        )
    return product


def upsert_quota(
    db: Session,
    *,
    tenant_id: str,
    product_id: str,
    period: str,
    limits: dict[str, int | None],
) -> tuple[QuotaPolicy, str]:
    """One row per (tenant, product, period): a second write edits the row it already made.

    A dimension sent as None means "unlimited", which is not the same as 0; 0 caps the window
    at nothing and therefore blocks every call in it.
    """
    product = _quota_target_or_422(db, tenant_id, product_id, period)
    for column, value in limits.items():
        if value is not None and value < 0:
            raise MarketplaceError(
                422,
                f"{column}={value} is negative; a quota is either a non-negative ceiling or "
                f"null to leave {LIMIT_UNITS[column]} uncapped",
            )
    row = (
        db.query(QuotaPolicy)
        .filter(
            QuotaPolicy.tenant_id == tenant_id,
            QuotaPolicy.product_id == product.id,
            QuotaPolicy.period == period,
        )
        .first()
    )
    outcome = "updated" if row is not None else "created"
    if row is None:
        row = QuotaPolicy(tenant_id=tenant_id, product_id=product.id, period=period)
        db.add(row)
    for column in ("max_requests", "max_total_tokens", "max_cost_minor_units"):
        if column in limits:
            setattr(row, column, limits[column])
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return row, outcome


def delete_quota(db: Session, *, tenant_id: str, product_id: str, period: str) -> bool:
    """Remove one ceiling; with no row for that triple the window is unconditionally open."""
    deleted = (
        db.query(QuotaPolicy)
        .filter(
            QuotaPolicy.tenant_id == tenant_id,
            QuotaPolicy.product_id == product_id,
            QuotaPolicy.period == period,
        )
        .delete()
    )
    db.commit()
    return bool(deleted)


def quota_entry(row: QuotaPolicy, product: ModelProduct | None) -> dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "product_id": row.product_id,
        "period": row.period,
        "max_requests": row.max_requests,
        "max_total_tokens": row.max_total_tokens,
        "max_cost_minor_units": row.max_cost_minor_units,
        "display_name": product.display_name if product else "(product removed)",
        "model_name": bare_model_name(product) if product else "",
        "currency": product.currency if product else "",
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _subscription_state(
    db: Session, tenant_id: str, product: ModelProduct
) -> tuple[str, MarketplaceSubscription | None]:
    """How the subscription table currently stands for this pair, in words the refusal quotes."""
    row = (
        db.query(MarketplaceSubscription)
        .filter(
            MarketplaceSubscription.tenant_id == tenant_id,
            MarketplaceSubscription.product_id == product.id,
        )
        .first()
    )
    if row is None:
        return "no row in marketplace_subscriptions", None
    if row.status == MarketplaceSubscription.STATUS_APPROVED:
        return f"marketplace_subscriptions row '{row.id}' is approved", row
    if row.status == MarketplaceSubscription.STATUS_PENDING:
        return f"marketplace_subscriptions row '{row.id}' is still pending an administrator decision", row
    return (
        f"marketplace_subscriptions row '{row.id}' was rejected by '{row.decided_by}'",
        row,
    )


def _breach(
    policy: QuotaPolicy, reading: dict[str, Any], product: ModelProduct, tenant_id: str
) -> str | None:
    """The first capped dimension the window has already reached, described in one sentence.

    The window holds what has been booked plus what is still in flight, and this call would add
    to it, so a reading that already equals the ceiling is a refusal rather than the last
    permitted call.
    """
    for column in ("max_requests", "max_total_tokens", "max_cost_minor_units"):
        limit = getattr(policy, column)
        if limit is None:
            continue
        unit = LIMIT_UNITS[column]
        value = {
            "max_requests": reading["requests_counted"],
            "max_total_tokens": reading["total_tokens"],
            "max_cost_minor_units": reading["cost_minor_units"],
        }[column]
        if value >= limit:
            detail = (
                f"quota exceeded: quota_policies row '{policy.id}' caps {column} at {limit} {unit} "
                f"for product '{product.id}' ('{product.display_name}') used by tenant "
                f"'{tenant_id}', and the {policy.period} window {reading['window_label']} already "
                f"holds {value} {unit}"
            )
            if column == "max_requests" and reading["open_calls"]:
                detail += (
                    f" ({reading['requests']} booked in usage_events + {reading['open_calls']} "
                    "task(s) still queued or running)"
                )
            if column == "max_cost_minor_units" and reading["events_without_cost"]:
                detail += (
                    f" (the reading ignores {reading['events_without_cost']} ledger row(s) booked "
                    "without a cost figure)"
                )
            return detail
    return None


def evaluate_call_gate(
    db: Session,
    *,
    tenant_id: str,
    provider_id: str,
    model_ref: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """What the marketplace says about a call about to be submitted or streamed.

    This function only reads: it never books anything and never writes a row, so a refusal
    cannot leave a trace in the ledger it is measuring.
    """
    verdict: dict[str, Any] = {
        "enforced": False,
        "decision": "allow",
        "reason": "gate_disabled",
        "product_id": None,
        "status_code": None,
        "detail": "",
    }
    if not settings.marketplace_gate_enabled:
        return verdict
    product = product_for_call(db, tenant_id=tenant_id, provider_id=provider_id, model_ref=model_ref)
    if product is None:
        verdict["reason"] = "not_listed"
        verdict["detail"] = (
            f"no enabled and published product maps to vendor '{provider_id}' model "
            f"'{model_ref}', so the marketplace does not judge this call"
        )
        return verdict
    verdict["product_id"] = product.id
    verdict["enforced"] = True
    state_text, row = _subscription_state(db, tenant_id, product)
    if row is None or row.status != MarketplaceSubscription.STATUS_APPROVED:
        verdict["decision"] = "deny"
        verdict["status_code"] = 403
        verdict["reason"] = "no_subscription" if row is None else row.status
        verdict["detail"] = (
            f"marketplace refusal: this call uses listed product '{product.id}' "
            f"('{product.display_name}', vendor '{product.provider_id}', model "
            f"'{bare_model_name(product)}') but {state_text} for tenant '{tenant_id}'; "
            "an approved subscription is required before the product can be called"
        )
        return verdict
    for policy in quota_rows(db, tenant_id=tenant_id, product_id=product.id):
        reading = usage_in_window(
            db, tenant_id=tenant_id, product=product, period=policy.period, now=now
        )
        detail = _breach(policy, reading, product, tenant_id)
        if detail is not None:
            verdict["decision"] = "deny"
            verdict["status_code"] = 429
            verdict["reason"] = "quota_exceeded"
            verdict["detail"] = detail
            verdict["quota_policy_id"] = policy.id
            verdict["window"] = reading
            return verdict
    verdict["reason"] = "within_quota"
    return verdict


def enforce_call_gate(
    db: Session,
    *,
    tenant_id: str,
    provider_id: str,
    model_ref: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """``evaluate_call_gate`` raised into an HTTP refusal; allowed calls return the verdict."""
    verdict = evaluate_call_gate(
        db, tenant_id=tenant_id, provider_id=provider_id, model_ref=model_ref, now=now
    )
    if verdict["decision"] == "deny":
        raise MarketplaceError(verdict["status_code"], verdict["detail"])
    return verdict
