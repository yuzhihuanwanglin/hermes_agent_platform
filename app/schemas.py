from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator, field_validator

from app.model_ref import parse_model_ref


def _normalize_model_text(value: str) -> str:
    """Validate a model reference before the provider is known.

    The registry lives in the database, so at this layer no segment can be judged a provider
    id; the text is kept verbatim and the split happens in the route that owns the session.
    """
    return parse_model_ref(value, field="model", known_providers=frozenset()).text


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    api_key: str = Field(min_length=16, max_length=128)
    concurrency_limit: int = Field(default=100, ge=1, le=10000)


class TenantOut(BaseModel):
    id: str
    name: str
    api_key: str
    status: str
    concurrency_limit: int


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "suspended"] | None = None
    concurrency_limit: int | None = Field(default=None, ge=1, le=10000)


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    system_prompt: str = ""
    model: str = "gpt-4o-mini"
    provider: str | None = Field(default=None, max_length=60)
    model_parameters: dict[str, Any] = Field(default_factory=dict)
    tools: list[str] = Field(default_factory=list)
    memory_mode: Literal["none", "session", "long_term"] = "session"

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        return _normalize_model_text(value)

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, value: str | None) -> str | None:
        # A blank states nothing, exactly as if the key were absent; it must not read back as a
        # provider named "" and then fail the catalog check with a name nobody typed.
        return None if value is None or not value.strip() else value.strip()


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    system_prompt: str | None = None
    model: str | None = None
    provider: str | None = Field(default=None, max_length=60)
    model_parameters: dict[str, Any] | None = None
    tools: list[str] | None = None
    memory_mode: Literal["none", "session", "long_term"] | None = None
    enabled: bool | None = None

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str | None) -> str | None:
        return None if value is None else _normalize_model_text(value)

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, value: str | None) -> str | None:
        return None if value is None or not value.strip() else value.strip()


class AgentModelProviderUpdate(BaseModel):
    provider: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=200)
    model_tier: Literal["auto", "standard", "high", "max"] | None = None
    api_token: str | None = Field(default=None, min_length=1, max_length=4096)

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        return _normalize_model_text(value)

    @field_validator("api_token")
    @classmethod
    def validate_api_token(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("api_token must not be blank")
        return value


class AgentCodingRuntimeUpdate(BaseModel):
    workspace_path: str = Field(min_length=1, max_length=1024)
    opencode_url: str = Field(min_length=1, max_length=2048)


class AgentOut(AgentCreate):
    id: str
    tenant_id: str
    enabled: bool
    model_provider: str = "platform"
    model_ref: str
    model_tier: Literal["auto", "standard", "high", "max"] = "auto"


class ModelProviderCreate(BaseModel):
    id: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9][a-z0-9_-]{0,59}$")
    name: str = Field(default="", max_length=200)
    base_url: str = Field(min_length=1, max_length=2048)
    protocol: str = Field(default="openai-chat-completions", min_length=1, max_length=60)
    api_token: str | None = Field(default=None, min_length=1, max_length=4096)
    models: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    reasoning_model_pattern: str | None = Field(default=None, max_length=500)
    default_model: str | None = Field(default=None, max_length=200)
    fallback_providers: list[str] = Field(default_factory=list)
    runtime_provider_ref: str | None = Field(default=None, max_length=120)
    enabled: bool = True


class ModelProviderUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    base_url: str | None = Field(default=None, max_length=2048)
    protocol: str | None = Field(default=None, min_length=1, max_length=60)
    api_token: str | None = Field(default=None, min_length=1, max_length=4096)
    clear_api_token: bool = False
    models: list[str] | None = None
    capabilities: list[str] | None = None
    reasoning_model_pattern: str | None = Field(default=None, max_length=500)
    default_model: str | None = Field(default=None, max_length=200)
    fallback_providers: list[str] | None = None
    runtime_provider_ref: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None


class ModelProviderOut(BaseModel):
    id: str
    name: str
    base_url: str | None
    protocol: str
    api_token_configured: bool
    models: list[str]
    capabilities: list[str]
    reasoning_model_pattern: str | None
    default_model: str | None
    fallback_providers: list[str]
    runtime_provider_ref: str | None
    enabled: bool
    builtin: bool


class TaskCreate(BaseModel):
    agent_id: str
    input: dict[str, Any] = Field(default_factory=dict)
    session_id: str | None = Field(default=None, max_length=128)
    route: Literal["auto", "assistant", "coding"] = "auto"
    model_tier: Literal["auto", "standard", "high", "max"] | None = None
    file_ids: list[str] = Field(default_factory=list)
    mode: str = Field(default="sync", pattern="^(sync|async)$")
    priority: int = Field(default=50, ge=1, le=100)
    webhook_url: str | None = None
    webhook_secret: str | None = Field(default=None, max_length=128)


# The snapshot keeps everything the worker needs: the credential blob, the product the admission
# gate judged against, and the runtime addressing of the caller's own Agent. Only the keys named
# here may leave the API, so an internal key added to the snapshot later stays inside the platform
# until someone lists it on purpose.
TENANT_VISIBLE_TASK_CONFIG = (
    "model",
    "model_parameters",
    "model_provider",
    "model_tier",
    "model_route",
    "tools",
    "memory_mode",
    "execution_backend",
    "routing_decision",
    "execution_plan",
)


class TaskOut(BaseModel):
    id: str
    tenant_id: str
    agent_id: str
    status: str
    mode: str
    priority: int
    input: dict[str, Any]
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    progress: int
    webhook_url: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None

    @field_validator("config_snapshot")
    @classmethod
    def project_for_tenant(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Keep the whitelisted keys and turn the credential blob into a presence flag."""
        projected = {key: value[key] for key in TENANT_VISIBLE_TASK_CONFIG if key in value}
        if "model_api_key_encrypted" in value:
            projected["model_api_key_configured"] = bool(value["model_api_key_encrypted"])
        return projected


class PublicationTarget(BaseModel):
    audience: Literal["all_tenants", "tenant"]
    tenant_id: str | None = Field(default=None, max_length=60)

    @model_validator(mode="after")
    def audience_shape(self):
        if self.audience == "tenant" and not (self.tenant_id or "").strip():
            raise ValueError("audience 'tenant' needs a tenant_id")
        if self.audience == "all_tenants" and (self.tenant_id or "").strip():
            raise ValueError("audience 'all_tenants' must not carry a tenant_id")
        return self


class PublicationOut(BaseModel):
    audience: str
    tenant_id: str | None
    created_at: datetime | None = None


class ModelProductCreate(BaseModel):
    provider_id: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9][a-z0-9_-]{0,59}$")
    model_ref: str = Field(min_length=1, max_length=200)
    display_name: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=2000)
    category: str = Field(default="", max_length=60)
    context_window: int | None = Field(default=None, gt=0)
    input_unit_price: int | None = Field(default=None, ge=0)
    output_unit_price: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    price_unit: int = Field(default=1000000, gt=0)
    enabled: bool = True

    @field_validator("model_ref")
    @classmethod
    def normalize_ref(cls, value: str) -> str:
        return _normalize_model_text(value)


class ModelProductUpdate(BaseModel):
    """``provider_id`` and ``model_ref`` stay fixed: re-pointing a product at another model
    would silently rewrite what its publications and prices describe."""

    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, max_length=60)
    context_window: int | None = Field(default=None, gt=0)
    input_unit_price: int | None = Field(default=None, ge=0)
    output_unit_price: int | None = Field(default=None, ge=0)
    clear_input_price: bool = False
    clear_output_price: bool = False
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    price_unit: int | None = Field(default=None, gt=0)
    enabled: bool | None = None


class ModelProductOut(BaseModel):
    id: str
    provider_id: str
    model_ref: str
    model_name: str
    display_name: str
    summary: str
    category: str
    context_window: int | None
    input_unit_price: int | None
    output_unit_price: int | None
    currency: str
    price_unit: int
    priced: bool
    enabled: bool
    publications: list[PublicationOut] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ProductPublicationsReplace(BaseModel):
    targets: list[PublicationTarget] = Field(default_factory=list)


class SubscriptionCreate(BaseModel):
    product_id: str = Field(min_length=1, max_length=60)
    requested_reason: str = Field(default="", max_length=1000)


class SubscriptionDecision(BaseModel):
    """No free-text note: the subscription table has no decision-comment column and this
    batch does not add one."""

    decision: Literal["approve", "reject"]


class SubscriptionOut(BaseModel):
    id: str
    tenant_id: str
    product_id: str
    status: str
    requested_reason: str
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime | None
    updated_at: datetime | None
    display_name: str
    model_name: str
    category: str
    currency: str
    priced: bool


class MarketplaceEntryOut(BaseModel):
    """The anonymous listing payload: display copy and price only."""

    id: str
    display_name: str
    summary: str
    category: str
    model_name: str
    context_window: int | None
    input_unit_price: int | None
    output_unit_price: int | None
    currency: str
    price_unit: int
    priced: bool


class QuotaPolicyUpsert(BaseModel):
    """A ceiling is sent whole: an omitted dimension is left as it stands, a null clears it.

    0 and null are different answers here, so the model keeps nulls instead of dropping them.
    """

    tenant_id: str = Field(min_length=1, max_length=36)
    product_id: str = Field(min_length=1, max_length=36)
    period: Literal["day", "month"]
    max_requests: int | None = Field(default=None, ge=0)
    max_total_tokens: int | None = Field(default=None, ge=0)
    max_cost_minor_units: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _at_least_one_dimension(self) -> "QuotaPolicyUpsert":
        if all(
            value is None
            for name, value in self.model_dump().items()
            if name.startswith("max_")
        ):
            raise ValueError(
                "no dimension was given: send at least one of max_requests, max_total_tokens, "
                "max_cost_minor_units (null means that dimension is unlimited, so a row that "
                "caps nothing should be deleted instead)"
            )
        return self


class QuotaPolicyOut(BaseModel):
    id: str
    tenant_id: str
    product_id: str
    period: str
    max_requests: int | None
    max_total_tokens: int | None
    max_cost_minor_units: int | None
    display_name: str
    model_name: str
    currency: str
    created_at: datetime | None
    updated_at: datetime | None


class UsageCellOut(BaseModel):
    """One board cell: what the window's ledger rows say about one product for one tenant.

    The identifiers are nullable because a call the admission gate never attributed to a listed product
    belongs to neither, and the ``totals`` row spans both dimensions.
    """

    product_id: str | None
    product_name: str | None
    currency: str | None
    tenant_id: str | None
    tenant_name: str | None
    calls: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    priced_calls: int = Field(ge=0)
    calls_without_cost: int = Field(ge=0)
    cost_minor_units: int = Field(ge=0)
    tokens_without_cost: int = Field(ge=0)
    fallback_attempts: int = Field(ge=0)
    calls_with_fallback: int = Field(ge=0)
    answered_by_other_product: int = Field(ge=0)
    avg_latency_ms: int = Field(ge=0)
    p50_latency_ms: int = Field(ge=0)
    p95_latency_ms: int = Field(ge=0)


class UsageOverviewOut(BaseModel):
    """The administrator usage board: cells keyed by product and tenant plus the window they cover."""

    period: str
    window_start: datetime
    window_end: datetime
    window_label: str
    filters: dict[str, str | None]
    cells: list[UsageCellOut]
    totals: UsageCellOut


class TenantUsageOut(BaseModel):
    """The tenant's own two readings: the current quota period plus a trailing 30 days.

    Both halves come from the same aggregation as the administrator board, narrowed to one tenant, so
    the two sides cannot report different figures for the same rows. Nothing here is a balance or an
    invoice: only ``usage_events`` rows that this tenant's calls produced.
    """

    tenant_id: str
    current: UsageOverviewOut
    last_30_days: UsageOverviewOut
