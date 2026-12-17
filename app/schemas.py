from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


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
    model_parameters: dict[str, Any] = Field(default_factory=dict)
    tools: list[str] = Field(default_factory=list)
    memory_mode: Literal["none", "session", "long_term"] = "session"


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    system_prompt: str | None = None
    model: str | None = None
    model_parameters: dict[str, Any] | None = None
    tools: list[str] | None = None
    memory_mode: Literal["none", "session", "long_term"] | None = None
    enabled: bool | None = None


class AgentModelProviderUpdate(BaseModel):
    provider: Literal["platform", "openai", "qwen", "deepseek"]
    model: str = Field(min_length=1, max_length=200)
    model_tier: Literal["auto", "standard", "high", "max"] = "auto"
    api_token: str | None = Field(default=None, min_length=1, max_length=4096)

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("model must not be blank")
        return normalized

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
    model_provider: Literal["platform", "openai", "qwen", "deepseek"] = "platform"
    model_tier: Literal["auto", "standard", "high", "max"] = "auto"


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
    def redact_credentials(cls, value: dict[str, Any]) -> dict[str, Any]:
        """The snapshot keeps the Fernet blob for the worker, so it must never leave the API."""
        if "model_api_key_encrypted" not in value:
            return value
        redacted = dict(value)
        redacted["model_api_key_configured"] = bool(redacted.pop("model_api_key_encrypted"))
        return redacted
