from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector

from app.config import MEMORY_VECTOR_DIMENSIONS
from app.database import Base
from app.model_ref import compose_model_ref


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    api_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    concurrency_limit: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(200), default="gpt-4o-mini")
    model_provider: Mapped[str] = mapped_column(String(60), default="platform")
    model_tier: Mapped[str] = mapped_column(String(20), default="auto")
    model_api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    # Which MODEL_CREDENTIAL_* key decrypts the blob above; a rotation leaves old rows readable
    # only because this says which version they were written under.
    model_api_key_version: Mapped[str | None] = mapped_column(String(16))
    model_parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    tools: Mapped[list] = mapped_column(JSON, default=list)
    memory_mode: Mapped[str] = mapped_column(String(30), default="session")
    coding_workspace: Mapped[str | None] = mapped_column(String(1024))
    opencode_base_url: Mapped[str | None] = mapped_column(String(2048), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    @property
    def model_ref(self) -> str:
        """Unified ``<provider>/<model>`` text for this Agent.

        The row keeps the provider in its own column so the fact has one home; the API
        reads and writes the single-string form.
        """
        # ``model`` is the bare vendor id, which may itself contain a separator for vendors such
        # as OpenRouter, so no segment of it is a provider here.
        return compose_model_ref(self.model_provider, self.model, known_providers=frozenset())


class ModelProvider(Base):
    """Hermes Provider registry: the platform-side vendor a model call is sent to.

    This is not an OpenCode Provider, which is the runtime-side ``provider.<id>``
    entry in opencode.json; ``runtime_provider_ref`` is the only link between them
    and it holds an opaque runtime key, never a resolved value.
    """

    __tablename__ = "model_providers"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    base_url: Mapped[str | None] = mapped_column(String(2048))
    protocol: Mapped[str] = mapped_column(String(60), default="openai-chat-completions")
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    # See ``agents.model_api_key_version``: the key version this row's token was written under.
    api_key_version: Mapped[str | None] = mapped_column(String(16))
    models: Mapped[list] = mapped_column(JSON, default=list)
    capabilities: Mapped[list] = mapped_column(JSON, default=list)
    reasoning_model_pattern: Mapped[str | None] = mapped_column(String(500))
    default_model: Mapped[str | None] = mapped_column(String(200))
    fallback_providers: Mapped[list] = mapped_column(JSON, default=list)
    runtime_provider_ref: Mapped[str | None] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ModelProduct(Base):
    """Marketplace product: one Hermes Provider's model with display copy and a price.

    Prices are minor currency units per ``price_unit`` tokens and a null price means
    "not priced", never free. Nothing here repeats the vendor's base URL, protocol or
    credential: those live on the ``ModelProvider`` row reached through ``provider_id``,
    which is why deleting a referenced vendor row is refused rather than cascaded.
    """

    __tablename__ = "model_products"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    provider_id: Mapped[str] = mapped_column(
        String(60),
        ForeignKey("model_providers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    model_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(60), nullable=False, default="", index=True)
    context_window: Mapped[int | None] = mapped_column(Integer)
    input_unit_price: Mapped[int | None] = mapped_column(Integer)
    output_unit_price: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    price_unit: Mapped[int] = mapped_column(Integer, nullable=False, default=1000000)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("provider_id", "model_ref", name="uq_model_products_provider_model"),
    )

    @property
    def priced(self) -> bool:
        return self.input_unit_price is not None or self.output_unit_price is not None


class ProductPublication(Base):
    """Which audience a product is listed for. Two switches gate the catalog: this row
    plus ``ModelProduct.enabled``; a product with no publication row is invisible."""

    __tablename__ = "product_publications"

    AUDIENCE_ALL = "all_tenants"
    AUDIENCE_TENANT = "tenant"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    product_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("model_products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    audience: Mapped[str] = mapped_column(String(20), nullable=False, default=AUDIENCE_ALL)
    tenant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint(
            f"(audience = '{AUDIENCE_ALL}' AND tenant_id IS NULL) "
            f"OR (audience = '{AUDIENCE_TENANT}' AND tenant_id IS NOT NULL)",
            name="ck_product_publications_audience_shape",
        ),
        Index(
            "uq_product_publications_all_tenants",
            "product_id",
            unique=True,
            postgresql_where=text("audience = 'all_tenants'"),
            sqlite_where=text("audience = 'all_tenants'"),
        ),
        Index(
            "uq_product_publications_tenant",
            "product_id",
            "tenant_id",
            unique=True,
            postgresql_where=text("tenant_id IS NOT NULL"),
            sqlite_where=text("tenant_id IS NOT NULL"),
        ),
    )


class MarketplaceSubscription(Base):
    """One tenant's application to one product: one row per pair, decided in place.

    A rejected row goes back to ``pending`` when the same tenant applies again, so the
    pair never gains a second row. There is no ``expired`` value because nothing in this
    theme defines a validity period that could produce one.
    """

    __tablename__ = "marketplace_subscriptions"

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_products.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_PENDING, index=True)
    requested_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_by: Mapped[str | None] = mapped_column(String(60))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", name="uq_marketplace_subscriptions_tenant_product"),
        CheckConstraint(
            f"status in ('{STATUS_PENDING}', '{STATUS_APPROVED}', '{STATUS_REJECTED}')",
            name="ck_marketplace_subscriptions_status",
        ),
        CheckConstraint(
            f"(status = '{STATUS_PENDING}' AND decided_at IS NULL AND decided_by IS NULL) "
            f"OR (status in ('{STATUS_APPROVED}', '{STATUS_REJECTED}') "
            "AND decided_at IS NOT NULL AND decided_by IS NOT NULL)",
            name="ck_marketplace_subscriptions_decision_shape",
        ),
        Index("ix_marketplace_subscriptions_product_created", "product_id", "created_at"),
    )


class QuotaPolicy(Base):
    """One tenant's ceiling on one product for one calendar window.

    Every dimension is nullable on purpose and a null means that dimension is unlimited, never
    zero: an unset policy must not read as a blanket refusal. ``max_requests`` of 0 is a real
    value that blocks every submission, which is what makes the limit falsifiable.
    """

    __tablename__ = "quota_policies"

    PERIOD_DAY = "day"
    PERIOD_MONTH = "month"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_products.id", ondelete="CASCADE"), index=True, nullable=False
    )
    period: Mapped[str] = mapped_column(String(10), nullable=False, default=PERIOD_DAY)
    max_requests: Mapped[int | None] = mapped_column(Integer)
    max_total_tokens: Mapped[int | None] = mapped_column(Integer)
    max_cost_minor_units: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "product_id", "period", name="uq_quota_policies_tenant_product_period"
        ),
        CheckConstraint(
            f"period in ('{PERIOD_DAY}', '{PERIOD_MONTH}')", name="ck_quota_policies_period"
        ),
        CheckConstraint(
            "max_requests is null or max_requests >= 0", name="ck_quota_policies_requests_non_negative"
        ),
        CheckConstraint(
            "max_total_tokens is null or max_total_tokens >= 0", name="ck_quota_policies_tokens_non_negative"
        ),
        CheckConstraint(
            "max_cost_minor_units is null or max_cost_minor_units >= 0",
            name="ck_quota_policies_cost_non_negative",
        ),
    )


class UsageEvent(Base):
    """Usage ledger: one append-only row per billed model call.

    ``tasks.result.usage`` stays the per-task answer payload; this table is the only
    queryable record of what a call consumed, so no second metering source may be introduced.
    A quota reading may add admitted-but-unbooked task rows on top of it, which count calls
    in flight and meter nothing. ``product_id`` names the product the answering vendor
    and model map to, and is null for a call no listing covers; it carries no foreign key
    because the ledger is append-only and a product row may be deleted later.
    ``charged_product_id`` is the product the admission gate judged the call against, which is the
    one a quota window decrements; it differs from ``product_id`` only when a failover answered on
    another vendor, and stays null when the gate judged nothing (switched off, or never listed).
    """

    __tablename__ = "usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    task_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tasks.id", ondelete="SET NULL"), index=True
    )
    product_id: Mapped[str | None] = mapped_column(String(36), index=True)
    charged_product_id: Mapped[str | None] = mapped_column(String(36))
    provider_name: Mapped[str] = mapped_column(String(60), nullable=False)
    model_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    vendor_reported_usage: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cost_minor_units: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


Index("ix_usage_events_tenant_created", UsageEvent.tenant_id, UsageEvent.created_at)
Index("ix_usage_events_product_created", UsageEvent.product_id, UsageEvent.created_at)
# No unique index on ``task_id`` here on purpose: the owner's 12-20 ruling keeps that constraint out
# of this batch, so one-row-per-task is enforced by the task row lock and the pre-write check in
# ``app/usage.py`` rather than by the schema. ``migrations/parked/20261220_018_*.py`` holds the
# deferred schema rule.


class TaskStatus(str, Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    timed_out = "timed_out"


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(20), default=TaskStatus.queued.value)
    mode: Mapped[str] = mapped_column(String(20), default="sync")
    priority: Mapped[int] = mapped_column(Integer, default=50)
    webhook_url: Mapped[str | None] = mapped_column(String(2048))
    webhook_secret: Mapped[str | None] = mapped_column(String(128))
    input: Mapped[dict] = mapped_column(JSON, default=dict)
    config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


Index("ix_tasks_tenant_status", Task.tenant_id, Task.status)
Index(
    "uq_tasks_tenant_idempotency",
    Task.tenant_id,
    Task.idempotency_key,
    unique=True,
    postgresql_where=Task.idempotency_key.is_not(None),
    sqlite_where=Task.idempotency_key.is_not(None),
)


class FileAsset(Base):
    __tablename__ = "file_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(255), default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MemorySession(Base):
    __tablename__ = "memory_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    external_session_id: Mapped[str] = mapped_column(String(128), index=True)
    summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class MemoryEntry(Base):
    __tablename__ = "memory_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    memory_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("memory_sessions.id", ondelete="CASCADE"), index=True
    )
    scope: Mapped[str] = mapped_column(String(20), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(MEMORY_VECTOR_DIMENSIONS))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
